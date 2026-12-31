#pragma once
/* Wait for the menu to settle. When Leonida owns the block, only attach
 * to a verified complete menu. Never start its block loader a second time. */
static int open_display(int peer,int *tries) {
    static const uint64_t signature=OWN_MAGIC;
    if (peer<0) return -1;
    if (peer) {
        if (!qs_matches(g_base+OWN_MARK,&signature,sizeof signature)) return 0;
        enum menu_kind kind=menu_kind();
        if (kind==ALONE) return 0; /* Leonida has not installed its hooks yet. */
        if (kind!=WITH_LE) {
            /* Allow a partially installed menu to settle. Never take it over. */
            if (++*tries<OWN_TRIES) return 0;
            lg("Unrecognized Leonida menu. Skipping Display integration.");
            return -1;
        }
    }
    /* The Settings registry can be present before its lists are populated.
     * Wait outside the game pause and do not spend any allocation retries. */
    struct option_binding options;
    if (!find_options(&options)) return 0;
    if (!peer) {
        if (le_running()!=0 || menu_kind()!=ALONE) return -1;
        int result=own_ensure(g_pid,g_base);
        if (result!=1) return result==OWN_LATER && ++*tries<OWN_TRIES ? 0 : -1;
    }
    if (game_stop()) return -1;
    int ok=publish_menu(peer ? WITH_LE : ALONE,&options);
    game_cont();
    if (!ok) return -1;
    menu_begin();
    lg("Display > Upscaling ready (%s)",peer ? "shared with Leonida" : "standalone");
    return 1;
}
