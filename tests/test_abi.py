"""Exercise the compiled PS5 adapter with simulated renderer and PSML callbacks.
Run after qssr/build.py. Requires clang and Unicorn, no GPU or console.
"""
import math
import re
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import unicorn as uc
from unicorn import x86_const as x

ver = '01.002.001' if '--version' in sys.argv and sys.argv[sys.argv.index('--version')+1]=='01.002.001' else '01.003.001'
VERSIONS = {
    '01.003.001': dict(
        exp=0x61f5a43, view=0xb32f990, vt=0xa2a85d0, taa=0x61f9980, rec=0x61f5780, copy=0x61fbe40,
        def_scale=0x9bda204, provider=0xb32ed18, lod_mode=0xe2af0c4, mask_slot=0xb32fd36,
        dims=0x64143a0, draw_site=0x61f5ca0, resize_site=0x6414689, scale_site=0x61f98e0,
        apply_site=0x36f9c5d, out_off=0x9e0, raw_off=0xdb0,
        allocate=0x8ec6980, map=0x8ec69f0, light_index=0xbe6093c, light_buffers=0xbe605e0,
        copies=(0x847ade9,0x8484260), memcpy=0x8ec7830,
    ),
    '01.002.001': dict(
        exp=0x62e6f23, view=0xb3d2db0, vt=0xa34c440, taa=0x62eae60, rec=0x62e6c60, copy=0x62ed320,
        def_scale=0x9c7b9ec, provider=0xb3d2138, lod_mode=0xe392a44, mask_slot=0xb3d3156,
        dims=0x64fe0a0, draw_site=0x62e7180, resize_site=0x64fe389, scale_site=0x62eadc0,
        apply_site=0x384294b, out_off=0x9c0, raw_off=0xd90,
        allocate=0x8f669a0, map=0x8f66a10, light_index=0xbf03abc, light_buffers=0xbf03760,
        copies=(0x850615b,0x850f570), memcpy=0x8f67840,
    ),
}
V = VERSIONS[ver]
src = Path(__file__).resolve().parents[1]/'src'
header = (src/'obj'/ver/'qssr_code.h').read_text()
code = bytes(map(int,header.split('qs_code[] = {')[1].split('};')[0].split(',')))
packets = bytes(map(int,header.split('qs_packets[] = {')[1].split('};')[0].split(',')))
# Both versions must build the exposure unit, even when PSML is the runtime fallback.
light = bytes(map(int,header.split('qs_light_code[] = {')[1].split('};')[0].split(',')))
light_at, light_end = map(int,re.search(r'QS_LIGHT==(\d+)u && QS_LIGHT_END==(\d+)u',header).groups())
assert light and light_at + len(light) <= light_end
if ver == '01.002.001':
    assert light_end <= 0x8f6be00  # Leonida 3.3.0 and 3.4.0 reserve the next bytes for 120 Hz.
pm4 = int(re.search(r'QS_PM4==(\d+)u',header)[1])
routes = {}
originals = {}
for line in header.split('qs_routes[] = {')[1].split('};')[0].splitlines():
    if not line.strip():
        continue
    address, size, *pieces = re.findall(r'0x[0-9a-f]+|\d+',line)
    assert len(pieces)==2*int(size)
    originals[int(address,16)] = bytes(map(int,pieces[:int(size)]))
    routes[int(address,16)] = bytes(map(int,pieces[int(size):]))


def shader_upload(base,site,program):
    # Exercise the emitted call with the source and destination ending at
    # unmapped guard pages. Only the game's regular memcpy is simulated.
    u=uc.Uc(uc.UC_ARCH_X86,uc.UC_MODE_64)
    copy=base+V['memcpy']
    assert originals[site]==b'\xe8'+struct.pack('<i',V['memcpy']-site-5)
    for addr,data in ((base+site,routes[site]),(base+light_at,light),(copy,b'\xc3')):
        u.mem_map(addr&~4095,4096)
        u.mem_write(addr,data)
    state=base+int(re.search(r'QS_STATE==(\d+)u',header)[1])
    u.mem_map(state&~4095,4096)
    n=len(program)
    size=(n+4095)&~4095
    src_end,dst_end,stack=0x18000000,0x19000000,0x1a000000
    u.mem_map(src_end-size,size,uc.UC_PROT_READ)
    u.mem_map(dst_end-size,size,uc.UC_PROT_WRITE)
    u.mem_map(stack-4096,4096)
    u.mem_write(src_end-n,program)
    args=(x.UC_X86_REG_RDI,x.UC_X86_REG_RSI,x.UC_X86_REG_RDX)
    for reg,value in zip(args,(dst_end-n,src_end-n,n)):
        u.reg_write(reg,value)
    u.reg_write(x.UC_X86_REG_RSP,stack)
    calls=[]
    def memcpy(cpu,pc,length,user):
        calls.append(pc)
        assert tuple(cpu.reg_read(reg) for reg in args)==(dst_end-n,src_end-n,n)
        cpu.mem_write(dst_end-n,program)
        cpu.reg_write(x.UC_X86_REG_RAX,dst_end-n)
        for reg in args:
            cpu.reg_write(reg,0)
    u.hook_add(uc.UC_HOOK_CODE,memcpy,begin=copy,end=copy)
    u.emu_start(base+site,base+site+5,count=50000)
    assert calls==[copy] and u.reg_read(x.UC_X86_REG_RIP)==base+site+5
    assert u.reg_read(x.UC_X86_REG_RSP)==stack and u.reg_read(x.UC_X86_REG_RAX)==dst_end-n
    return bytes(u.mem_read(dst_end-n,n)),bytes(u.mem_read(state,528))


def cables(base):
    # Right instructions, wrong program. Size and instruction checks alone
    # must never select these lookalikes or the shortened copies.
    vs,ps=V['copies']
    for site,size,words in ((vs,0xca0,[(0x6d4,0x3e3a34f0),(0x7f0,0x3e1c3cf0)]),
                            (ps,0x810,[(0x6c,0x7c080b06)])):
        data=bytearray(size)
        for offset,word in words:
            struct.pack_into('<I',data,offset,word)
        for program in (bytes(data),bytes(data[:7])):
            assert shader_upload(base,site,program)==(program,bytes(528))


def layout():
    fields = ['report.active','report.phase','report.width','report.height',
              'report.input','report.sharpness','report.input_scale','report.frames','report.skipped','report.requested',
              'report.snapshots','report.bypasses','report.retained','report.launches','report.aux_frames','report.dirty',
              'api.dispatch','context','input_lines','output_lines','input_scale']
    fields+=['report.bytes','lights','smooth','pre','lit']
    with TemporaryDirectory() as directory:
        exe = Path(directory)/'layout.exe'
        c = Path(directory)/'layout.c'
        c.write_text('#include "qssr.h"\n#include <stdio.h>\nint main(void){\n'+
                     ''.join(f'printf("%zu\\n",offsetof(struct qs_state,{f}));\n' for f in fields)+
                     'printf("%u\\n%u\\n%u\\n%u\\n",QS_STATE,QS_CODE,QS_BOUND,QS_STANDBY);}\n')
        subprocess.run(['clang','-m64','-I',src/'qssr','-I',src/'game'/ver,c,'-o',exe],check=True)
        return dict(zip(fields+['state','code','bound','standby'],
                        map(int,subprocess.check_output([exe]).split())))


def exposure():
    # Reproduce the legacy recorder on an empty exposure handle. No user
    # game data is needed beyond the bytes verified by the build.
    at=V['exp']
    u=uc.Uc(uc.UC_ARCH_X86,uc.UC_MODE_64)
    u.mem_map(at&~4095,4096)
    u.mem_write(at,originals[at])
    try:
        u.emu_start(at,at+17,count=10)
    except uc.UcError as exc:
        assert exc.errno==uc.UC_ERR_READ_UNMAPPED and u.reg_read(x.UC_X86_REG_RIP)==at
    else:
        raise AssertionError('Expected old exposure read to require a valid handle')
    u.mem_write(at,routes[at])
    u.ctl_remove_cache(at,at+17)
    for rcx in (0,0x40081000):
        u.reg_write(x.UC_X86_REG_RCX,rcx)
        u.reg_write(x.UC_X86_REG_RDX,0xffffffff)
        u.emu_start(at,at+17,count=10)
        assert u.reg_read(x.UC_X86_REG_RIP)==at+17 and u.reg_read(x.UC_X86_REG_RDX)==0
    print('Original null exposure read reproduced. Internal exposure avoids the optional handle.')


def check(base, offsets, iw, ih, oh, lit=False):
    ow=oh*16//9
    input_bits=struct.unpack('<I',struct.pack('<f',ih/2160))[0]
    output_bits=struct.unpack('<I',struct.pack('<f',oh/2160))[0]
    u=uc.Uc(uc.UC_ARCH_X86,uc.UC_MODE_64)
    mapped=set()

    def put(p,data):
        for page in range(p&~4095,p+len(data),4096):
            if page not in mapped:
                u.mem_map(page,4096)
                mapped.add(page)
        u.mem_write(p,data)

    def write(p,fmt,*args):
        put(p,struct.pack('<'+fmt,*args))

    def get(p,fmt):
        return struct.unpack('<'+fmt,u.mem_read(p,struct.calcsize('<'+fmt)))

    state=base+offsets['state']
    view=base+V['view']
    vt=base+V['vt']
    taa=base+V['taa']
    rec=base+V['rec']
    copy=base+V['copy']
    cmd=base+0x18001000
    params=cmd+0x200
    submit=cmd+0x500
    context=cmd+0x600
    top=base+0x16010000
    rbp=top+0x200
    out=top+V['out_off']
    raw=top+V['raw_off']
    end=top+0x3000
    put(top-0x10000,bytes(0x14000))
    put(state,bytes(528))
    put(base+offsets['code'],code)
    put(base+pm4,packets)
    for rva,block in routes.items():
        put(base+rva,block)
    write(base+V['def_scale'],'f',2/3)
    write(base+V['provider'],'Q',view)
    write(base+V['lod_mode'],'II',1,0)
    write(view,'Q',vt)
    write(vt+104,'Q',taa)
    put(base+light_at,light)
    tls=cmd+0x2000
    u.reg_write(x.UC_X86_REG_FS_BASE,tls)
    write(tls,'Q',tls)
    write(tls-40,'Q',cmd-0x12610)
    gpu=cmd+0x4000
    put(gpu,bytes(0x10000))
    target=cmd+0x800
    alt=cmd+0x840
    for i in range(7):
        h=target+64*i
        write(h,'6Q',0,h,0,h,0,h)
    write(raw,'6Q',target+128,target+192,0,0,0,target+256)
    write(view+68,'4I',iw,ih,ow,oh)
    # Start with a nonzero manual setting. Let the compiled adapter borrow
    # Auto, then verify the next native pass gets the original value back.
    manual=-0.25
    write(view+168,'Iff',2,manual,manual)
    write(view+248,'ff',0.25,-0.5)
    write(base+V['mask_slot'],'H',0x634)
    write(view+328,'5Q',1,2,3,4,5)
    write(view+260,'4I',0,2,0,0x3f666666)
    write(raw+112,'Q',target+128)
    write(raw+136,'Q',target+192)
    write(state,'BBHH',1,offsets['standby'],ow,oh)
    # The simulated startup has already latched the preset. Put a different
    # size in the inactive copy to catch unintended changes on an Off/On.
    live_input = bool(int(re.search(r'#define QS_BUILT_LIVE_INPUT ([01])',header)[1]))
    other = 960 if ih==480 else 480
    other_bits = struct.unpack('<I',struct.pack('<f',other/2160))[0]
    initial,requested = ((other,other_bits),(ih,input_bits)) if live_input else ((ih,input_bits),(other,other_bits))
    for f,v in [('report.input',initial[0]),('report.input_scale',initial[1]),('output_lines',oh),
                ('input_lines',requested[0]),('input_scale',requested[1])]:
        write(state+offsets[f],'I',v)
    write(state+offsets['api.dispatch'],'Q',submit)
    write(state+offsets['context'],'Q',context)
    # The two game calls end in stub returns. Use the generated redirect
    # for the PSML callback so this also verifies stack alignment and ABI.
    dims=base+V['dims']
    for address in (taa,submit,dims,copy):
        put(address,b'\xc3')
    put(rec,b'\x48\x83\xec\x08\xe9'+struct.pack('<i',base+V['draw_site']-rec-9))
    put(base+V['draw_site']+5,b'\x48\x83\xc4\x08\xc3')
    tex=[cmd+0x80+i*32 for i in range(4)]
    for i,fmt in enumerate([71,71,29,22]):
        w,h=(iw,ih) if i else (ow,oh)
        write(tex[i],'8I',12+i,((w-1)&3)<<30|(fmt<<20),((h-1)<<14)|((w-1)>>2),
              0x91b00fac,0,0x700000,0,0)
    history=[target+320,target+384]
    write(view+632,'2Q',*history)
    for n,handle in enumerate(history):
        desc=cmd+0xb00+n*32
        write(desc,'8I',70+n,*get(tex[0]+4,'7I'))
        write(handle+24,'Q',desc)
    for h in (target,alt):
        write(h+24,'Q',tex[0])
    write(params,'6Q',*tex,0,0)
    write(params+60,'II',iw,ih)
    write(params+104,'I',1)
    regs=[x.UC_X86_REG_RDI,x.UC_X86_REG_RSI,x.UC_X86_REG_RDX]
    rsp=x.UC_X86_REG_RSP
    kept=[x.UC_X86_REG_RBX,x.UC_X86_REG_RBP,x.UC_X86_REG_R12,x.UC_X86_REG_R13,
          x.UC_X86_REG_R14,x.UC_X86_REG_R15]
    for k in kept:
        u.reg_write(k,0x904000+k)
    u.reg_write(x.UC_X86_REG_R14,view)
    u.reg_write(x.UC_X86_REG_RBP,rbp)
    saved=[u.reg_read(k) for k in kept]
    calls=[]

    def event(u,addr,size,_):
        assert u.reg_read(rsp)%16==8
        a,b,c=map(u.reg_read,regs)
        calls.append(addr)
        if addr==taa:
            assert (a,b)==(out,view) and get(c+61,'B')==(int(previous),)
            assert get(c,'6Q')==get(raw,'6Q')
            mode,_,fixed=get(view+168,'Iff')
            assert mode==(1 if entering and iw<ow else 2) and fixed==manual
            # Model the game updating the sampler cache inside native apply.
            bias=math.log2(iw/ow)-1 if mode==1 else fixed
            write(view+172,'f',bias)
            write(base+V['lod_mode']+4,'f',bias)
            write(a,'7Q',*outputs)
            write(gpu,'12I',*stock)
            write(cmd+16,'Q',gpu+48)
            u.reg_write(x.UC_X86_REG_RAX,out)
        elif addr==rec:
            assert c==raw and a<top and b!=view
            assert get(view+168,'I')==(2,)
            assert get(b+288,'2I')==(3,get(view+172,'I')[0])
            assert get(b+264,'I')==(int(drawing and not rebuild and fits),)
            assert get(b+88,'Q')==(override or target,)
            assert get(b+144,'Q')==(context,) and get(b+332,'B')==(int(masks),)
            if masks:
                assert get(b+560,'H')==(0x634,) and get(b+444,'I')==(3,)
                assert get(b+496,'5Q')==(1,2,3,4,5)
                assert get(b+428,'ii')==(-1,2)
            else:
                assert get(b+560,'H')==(0,)
            assert get(b+224,'4f')==(-0.25,-0.25,0.5,0.5)
            assert get(b+272,'4I')==(iw,ih,ow,oh)
            for k,v in zip(regs,[context,cmd,params]):
                u.reg_write(k,v)
        elif addr==copy:
            assert a!=view and calls[-2]==submit
            assert get(a+88,'Q')==(history[slot],) and get(a+136,'Q')==(0,)
            assert get(a+156,'I')==(0,) and get(a+465,'B')==(0,)
            assert get(a+632,'Q')==(override or target,)
            assert get(gpu,'I')==get(gpu+28,'I')==(0xc0031000,)
        elif addr==submit:
            assert (a,b)==(context,cmd) and c!=params and calls[-2]==rec
            assert get(c,'4Q')==tuple(tex) and get(c+104,'I')==((8 if sharp else 0)+(1 if known else 3),)
            if lit:
                # Two copies of 16 bytes lie ahead of this call. Play the GPU.
                assert get(cmd+16,'Q')==(gpu+48+56,) and get(context+smooth,'B')==(int(not known),)
                for p,source in ((gpu+48,scene+0x100+16*index),(gpu+76,screen+256)):
                    head,how,start,to,count=get(p,'IIQQI')
                    assert (head,how,start,count)==(0xc0055000,0xe0302000,source,0x40000010)
                    u.mem_write(to,bytes(u.mem_read(start,16)))
                if known:
                    pixel=get(get(c+32,'Q')[0],'8I')
                    assert pixel[1]>>20==0x4d and pixel[2:]==(0,0x90000fac,0,0,0,0)
                    assert get((pixel[0]|(pixel[1]&255)<<32)<<8,'f')==get(scene+0x100+16*index,'f')
                    assert get(c+48,'I')==get(state+offsets['pre'],'I')
                else: assert get(c+32,'Q')==(0,)
            assert get(c+108,'f')==(sharp,)
            if problem!='empty':
                own,=get(cmd+16,'Q')
                write(own,'6I',0xc0031000 if problem=='padding' else 0xc0031502,
                      32,24,1,1,0xeff91000)
                write(cmd+16,'Q',own+49152)
                if problem=='roll':
                    write(cmd,'Q',gpu+48)
            u.reg_write(x.UC_X86_REG_RAX,int(problem=='error'))
        else:
            assert addr==dims

    for p in (taa,rec,submit,dims,copy):
        u.hook_add(uc.UC_HOOK_CODE,event,begin=p,end=p)
    if lit:
        # Run the setup function, then describe GTA's two values.
        page,smooth,scene,screen=cmd+0x20000,0x9d44,cmd+0x30000,cmd+0x31000
        write(state+offsets['report.bytes'],'Q',0x10000)
        write(state+offsets['smooth'],'I',smooth)
        write(context+smooth,'B',1)
        put(page,b'\xa5'*0x4000)
        done=cmd+0x1f00
        for address in (base+V['allocate'],base+V['map'],done):
            put(address,b'\xc3')

        def system(u,addr,size,_):
            assert u.reg_read(rsp)%16==8
            args=[u.reg_read(r) for r in (*regs,x.UC_X86_REG_RCX,x.UC_X86_REG_R8,x.UC_X86_REG_R9)]
            if addr==base+V['allocate']:
                assert args[:3]==[0x4000,0x4000,12]
                write(args[3],'Q',0x1234000)
            else:
                assert args[1:]==[0x4000,0x33,0,0x1234000,0x4000] and get(args[0],'Q')==(0,)
                write(args[0],'Q',page)
            u.reg_write(x.UC_X86_REG_RAX,0)
        for address in (base+V['allocate'],base+V['map']):
            u.hook_add(uc.UC_HOOK_CODE,system,begin=address,end=address)
        write(top-8,'Q',done)
        u.reg_write(rsp,top-8)
        u.emu_start(base+light_at,done,count=20000)
        assert get(state+offsets['lights'],'Q')==(page,) and u.mem_read(page,0x4000)==bytes(0x4000)
        assert [u.reg_read(k) for k in kept]==saved
        for i in range(2):
            put(scene+64*i,bytes(32))
            write(scene+64*i+8,'IHH',1,16,0)
            write(scene+64*i+24,'Q',scene+0x100+16*i)
            write(base+V['light_buffers']+8*i,'Q',scene+64*i)
        write(screen+40,'Q',screen+64)
        write(screen+64+24,'Q',screen+128)
        write(screen+128,'4I',(screen+256)>>8&0xffffffff,0x04d00000|(screen+256)>>40,0,0x90000fac)
        write(raw+48,'Q',screen)
        write(base+V['light_index'],'I',0)
    previous=drawing=False
    known=fits=False
    copied=0
    frames=0
    active=0
    bypasses=0
    for enabled,override,problem in [
            (0,0,''),(1,alt,''),(1,0,''),(1,0,'alias'),(1,0,''),
            (1,alt,'extra'),(1,0,''),(1,0,'empty'),(1,alt,''),
            (1,0,'padding'),(1,0,'roll'),(1,0,'odd'),(1,0,''),
            (0,alt,''),(0,0,''),(1,0,''),(1,0,'error'),(1,0,'latched')]:
        calls.clear()
        sharp=(0,0.5,1.0)[frames%3]
        write(state+offsets['report.sharpness'],'f',sharp)
        rebuild=active!=enabled
        active=enabled
        if rebuild:
            write(state+offsets['report.requested'],'B',enabled)
            u.reg_write(rsp,top)
            u.emu_start(base+V['resize_site'],base+V['resize_site']+5,count=200)
            assert calls==[dims]
            calls.clear()
        write(top-8,'Q',end)
        u.reg_write(rsp,top-8)
        u.reg_write(regs[0],view)
        u.emu_start(base+V['scale_site'],end,count=200)
        assert get(view+144,'2I')==((input_bits,output_bits) if enabled else (0x3f2aaaab,0x3f2aaaab))
        assert u.reg_read(rsp)==top
        write(tex[1],'I',12 if problem=='alias' else 13)
        outputs=(target,101,102,103,104,105,override)
        slot=bypasses&1
        write(view+464,'BB',slot,slot^1)
        write(view+88,'7Q',*outputs)
        write(view+152,'B',int(problem=='extra'))
        masks=bool(override or problem=='padding')
        write(raw+96,'B',int(masks))
        write(raw+61,'B',0)
        write(cmd,'4Q',gpu,gpu+65536,gpu,gpu+65536)
        stock=[0xc0031502,(iw+7)//8,(ih+7)//8,1,1,0xc0007602,0x91,0xc0031502,(ow+7)//8,(oh+7)//8,1,1]
        if problem=='odd':
            stock[2]+=1
        entering=enabled and problem not in ('extra','latched')
        fits=True
        if lit:
            index=get(base+V['light_index'],'I')[0]^1
            write(base+V['light_index'],'I',index)
            for i in range(2):
                value=2+frames%5/10+(i!=index)
                write(scene+0x100+16*i,'4f',value,1/value,8,1/8)
            write(screen+256,'4f',0.5,0.5,0.5,0)
            if entering:
                now=bool(frames)
                fits=now==known
                known=now
        u.reg_write(regs[1],view)
        u.emu_start(base+V['apply_site'],base+V['apply_site']+19,count=5000)
        bypass=enabled and not problem
        mode,bias,fixed=get(view+168,'Iff')
        assert mode==2 and fixed==manual
        assert math.isclose(bias,math.log2(iw/ow)-1 if entering and iw<ow else manual,abs_tol=1e-6)
        assert calls==[taa]+([rec]+([] if problem=='alias' else [submit]) if entering else [])+([copy] if bypass else []), calls
        assert u.reg_read(x.UC_X86_REG_RIP)==base+V['apply_site']+19 and u.reg_read(rsp)==top
        assert u.reg_read(x.UC_X86_REG_RAX)==out
        assert [u.reg_read(k) for k in kept]==saved
        assert get(view+88,'7Q')==get(out,'7Q')==outputs
        assert get(raw+61,'B')==(0,)
        if bypass:
            stock[0]=stock[7]=0xc0031000
            assert get(state+offsets['report.launches'],'I')==(1,)
        assert get(gpu,'12I')==tuple(stock),problem
        previous=bypass
        drawing=enabled and problem in ('','odd','roll','padding')
        frames+=int(drawing)
        bypasses+=int(bypass)
        assert get(state+offsets['report.dirty'],'B')==(int(bypass),)
        assert get(state+offsets['report.bypasses'],'I')==(bypasses,)
        assert get(state+offsets['report.frames'],'I')==(frames,)
        assert get(state+offsets['report.snapshots'],'I')==(bypasses,)
        assert get(view+632,'2Q')==tuple(history) and get(view+464,'BB')==(slot,slot^1)
        assert get(state+offsets['report.retained'],'I')==(frames-bypasses,)
    assert get(state+offsets['report.skipped'],'I')==(2,)
    assert get(state+offsets['report.aux_frames'],'I')==(1,)



if __name__=='__main__':
    exposure()
    fields=layout()
    for address in (0x400000,0x21248000,0x4400120000):
        cables(address)
        for width,height in [(2560,1440),(1976,1112),(1920,1080),(1706,960),(1600,900),(1504,846),(1280,720),(853,480)]:
            for output in (1440,2160):
                check(address,fields,width,height,output)
                check(address,fields,width,height,output,True)
        print(f'{address:#x} scene exposure, all 16 size pairs, mip bias, mask bindings, TAA skip, map history, live toggles and fallbacks passed')
