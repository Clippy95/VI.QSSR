/* Public table fixtures contain only mock metadata. No PRX needed. */
#include <assert.h>
#include "qssr/verify.h"
struct qs_route { uint32_t site; uint8_t size,before[19],after[19]; };
#include "qssr_code.h"

struct fixture {
    struct qs_dyn tags[8];
    struct qs_sym symbols[QS_EXPORT_COUNT];
    char name[32],ids[QS_EXPORT_COUNT][16];
};
enum { META_VA=0x2000 };

/* Wrap the mock table in a container with a zero-filled code segment. */
static int read_fixture(uint32_t magic,const struct fixture *data,struct qs_offsets *out) {
    struct container {
        struct qs_self_header self;
        struct qs_self_segment segments[2];
        struct qs_elf_header elf;
        struct qs_phdr ph[3];
        uint8_t code[0x1000];
        struct fixture meta;
    } file={
        .self={.magic=magic,.size=sizeof file,.count=2},
        .segments={
            {0x800,offsetof(struct container,code),sizeof file.code,sizeof file.code},
            {0x100800,offsetof(struct container,meta),sizeof file.meta,sizeof file.meta}
        },
        .elf={.ident="\177ELF\2\1",.type=0xfe18,.machine=62,.phoff=sizeof file.elf,
              .phsize=sizeof file.ph[0],.count=3},
        .ph={{.type=1,.flags=1,.filesz=sizeof file.code},
             {.type=1,.va=META_VA,.filesz=sizeof file.meta},
             {.type=2,.va=META_VA,.filesz=sizeof data->tags}},
        .meta=*data
    };
    FILE *f=tmpfile();
    assert(f && fwrite(&file,sizeof file,1,f)==1);
    int valid=qs_prx_offsets(f,sizeof file,out);
    fclose(f);
    return valid;
}

static void check_symbols(void) {
    struct fixture data={.name=QS_MODULE_NAME};
    const uint64_t va=META_VA;
    struct qs_phdr code={.filesz=0x1000};
    struct qs_phdr meta={.va=va,.filesz=sizeof data};
    struct qs_phdr dyn={.va=va,.filesz=sizeof data.tags};
    struct qs_dyn tags[]={
        {5,va+offsetof(struct fixture,name)}, {10,sizeof data.name+sizeof data.ids},
        {6,va+offsetof(struct fixture,symbols)}, {11,sizeof(struct qs_sym)},
        {0x6100003f,sizeof data.symbols}, {0x61000043,0x020100000000ull},
        {0x61000047,0x3000100000000ull}, {0,0}
    };
    memcpy(data.tags,tags,sizeof tags);
#define QS_ID(field,nid,offset) nid "#D#A",
    const char ids[][16]={QS_PSML_EXPORTS(QS_ID)};
#undef QS_ID
    memcpy(data.ids,ids,sizeof ids);
    for (unsigned i=0;i<QS_EXPORT_COUNT;i++)
        data.symbols[i]=(struct qs_sym){sizeof data.name+i*16,0x12,3,3,0x500+i*32,16};
    struct qs_offsets got={0};
    const uint32_t formats[]={0xeef51454u,0x1d3d154fu};
    assert(!read_fixture(0,&data,&got));
    for (unsigned j=0;j<sizeof formats/sizeof *formats;j++) {
        memset(&got,0,sizeof got);
        assert(read_fixture(formats[j],&data,&got));
        for (unsigned i=0;i<QS_EXPORT_COUNT;i++) {
            assert(got.rva[i]==0x500+i*32);
            data.symbols[i].section=0;
            assert(!read_fixture(formats[j],&data,&got));
            data.symbols[i].section=3;
        }
    }
    puts("Both SELF formats require all eight exports. Unknown headers rejected.");
#define VALID() qs_psml_symbols((const uint8_t *)&data,&meta,&dyn,&code,&got)
    assert(VALID());
    for (unsigned i=0;i<QS_EXPORT_COUNT;i++) {
        assert(got.rva[i]==0x500+i*32);
        data.ids[i][12]='E'; /* only an alias from another library */
        assert(!VALID());
        data.ids[i][12]='D';
    }
    data.name[0]='X'; assert(!VALID()); data.name[0]='l';
    data.symbols[1].section=0; assert(!VALID()); data.symbols[1].section=3;
    data.symbols[1].value=data.symbols[0].value; assert(!VALID());
    data.symbols[1].value=code.filesz-1; assert(!VALID());
    data.symbols[1].value=0x520;
    for (unsigned i=0;i<5;i++) {
        data.tags[i].value=UINT64_MAX;
        assert(!VALID());
        data.tags[i]=tags[i];
    }
    dyn.filesz-=sizeof(struct qs_dyn); assert(!VALID());
#undef VALID
}

int main(int argc,char **argv) {
    check_symbols();
    struct qs_offsets off={0};
    assert(qs_verify_module("README.md",QS_MODULE_BYTES,qs_module_sha256,&off)==QS_FILE_INVALID);
    assert(qs_verify_module("src/obj/nonexistent.prx",QS_MODULE_BYTES,qs_module_sha256,&off)==QS_FILE_MISSING);
    puts("Moved exports, missing functions, wrong library, invalid ranges and malformed metadata passed");
    if (argc==2) {
        const char *path=argv[1];
        assert(qs_verify_module(path,QS_MODULE_BYTES,qs_module_sha256,&off)==QS_FILE_OK);
        /* Exercise the untested path using this same file and a different
           reference. Never modify the module, even in a temporary copy. */
        uint8_t other[32]={0};
        assert(qs_verify_module(path,QS_MODULE_BYTES,other,&off)==QS_FILE_UNTESTED);
        assert(!memcmp(&off,&qs_reference,sizeof off));
        memset(&off,0,sizeof off);
        assert(qs_verify_module(path,QS_MODULE_BYTES+1,qs_module_sha256,&off)==QS_FILE_UNTESTED);
        assert(!memcmp(&off,&qs_reference,sizeof off));
        puts("Reference PRX fingerprint and public table agree on all eight exports");
    }
}
