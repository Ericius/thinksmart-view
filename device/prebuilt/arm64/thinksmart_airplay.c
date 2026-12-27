/* ThinkSmart M8 and M10 receiver: per-connection display options in the parsed info
 * response and a one-time GStreamer graph change before the first frame.
 * This module is loaded only alongside the View's rotation plugin in UxPlay.
 * No client addresses, IDs or previous-session preferences are saved.
 */
typedef unsigned long U64;
typedef void *Obj;
typedef int Bool;
#define API __attribute__((visibility("default")))
#define NEXT ((void *)-1L)
#define NULL ((void *)0)
extern void *dlsym(void *, const char *);
extern void *dlopen(const char *, int);
extern int dlclose(void *);
extern int strcmp(const char *, const char *);
extern int strncmp(const char *, const char *, U64);
extern int puts(const char *);
extern Obj stdout,stderr;
extern void setlinebuf(Obj);
extern Obj gst_element_get_factory(Obj);
extern char *gst_object_get_name(Obj);
extern void g_free(Obj);
extern void g_error_free(Obj);
extern const char *plist_get_string_ptr(Obj, U64 *);
extern Obj plist_array_get_item(Obj,unsigned int);
extern void plist_set_uint_val(Obj,U64);
extern void plist_get_uint_val(Obj,U64 *);
extern void plist_get_bool_val(Obj,unsigned char *);

extern U64 gst_pipeline_get_type(void);
extern int g_type_check_instance_is_a(Obj,U64);
extern Obj gst_bin_get_by_name(Obj,const char *);
extern Obj gst_element_get_static_pad(Obj,const char *);
extern Obj gst_pad_get_peer(Obj);
extern Obj gst_pad_get_parent_element(Obj);
extern int gst_element_get_state(Obj,int *,int *,U64);
extern Obj gst_parse_bin_from_description(const char *,Bool,Obj);
extern int gst_bin_add(Obj,Obj);
extern int gst_bin_remove(Obj,Obj);
extern int gst_element_sync_state_with_parent(Obj);
extern int gst_element_link(Obj,Obj);
extern void gst_element_unlink(Obj,Obj);
extern void gst_object_unref(Obj);
extern Obj gst_object_ref(Obj);
extern void gst_util_set_object_arg(Obj,const char *,const char *);
extern void g_object_set(Obj,const char *,...);
extern void g_object_get(Obj,const char *,...);
extern U64 g_signal_connect_data(Obj,const char *,void (*)(Obj,Obj,Obj),Obj,Obj,int);
extern Obj gst_pad_get_current_caps(Obj);
extern Obj gst_caps_from_string(const char *);
extern Bool gst_caps_is_equal(Obj,Obj);
extern Obj gst_caps_get_structure(Obj,unsigned int);
extern Bool gst_structure_get_int(Obj,const char *,int *);
extern Bool gst_structure_get_fraction(Obj,const char *,int *,int *);
extern void gst_mini_object_unref(Obj);
extern int printf(const char *, ...);
static Obj (*lookup)(Obj,const char *);
static void (*insert)(Obj,const char *,Obj);
static int (*setstate)(Obj,int);
enum { NONE, PHONE, MAC, IPHONE, IPAD };
enum { ST_NULL=1, READY=2, PAUSED=3, PLAYING=4 };
static _Thread_local int pending;
static _Thread_local int screen_mode;
static _Atomic int video_mode;

__attribute__((constructor)) static void init_profile(void) {
    setlinebuf(stdout);setlinebuf(stderr);
    lookup=dlsym(NEXT,"plist_dict_get_item");
    insert=dlsym(NEXT,"plist_dict_set_item");
    setstate=dlsym(NEXT,"gst_element_set_state");
}
/* In gstwaylandsink 1.24.2 the property setter stores fullscreen, then
 * tries to resize self->window before it exists. The first frame constructs
 * the toplevel with the stored value. Keep that path and only defer the
 * redundant resize of a NULL window. Forward real resizes unchanged, even
 * when GModule loaded the Wayland library with local symbol visibility. */
API void gst_wl_window_ensure_fullscreen(Obj window,Bool enabled) {
    if (!window) return;
    const char *name="gst_wl_window_ensure_fullscreen";
    void (*resize)(Obj,Bool)=dlsym(NEXT,name);
    Obj handle=NULL;
    if (!resize) {
        enum { LAZY=1, NOLOAD=4 }; /* Linux/glibc on AArch64 */
        handle=dlopen("libgstwayland-1.0.so.0",LAZY|NOLOAD);
        if (handle) resize=dlsym(handle,name);
    }
    if (resize) resize(window,enabled);
    else puts("[single-view] Wayland window API unavailable");
    if (handle) dlclose(handle);
}
static int is_mac(const char *m) {
    return m && (!strncmp(m,"Mac",3) || !strncmp(m,"iMac",4) || !strncmp(m,"VirtualMac",10));
}

API Obj plist_dict_get_item(Obj node,const char *key) {
    Obj value=lookup(node,key);
    /* UxPlay reads usingScreen just before starting the AAC renderer on
     * this thread. The first video frame may not have arrived yet. */
    if (key && !strcmp(key,"usingScreen")) {
        unsigned char mirrored=0;
        if (value) plist_get_bool_val(value,&mirrored);
        screen_mode=mirrored ? video_mode : NONE;
    }
    /* UxPlay asks for model while accepting the mirroring/audio SETUP.
     * The earlier txtAirPlay query has no display entry. */
    if (key && !strcmp(key,"model")) {
        screen_mode=NONE;
        U64 length=0;
        const char *model = value ? plist_get_string_ptr(value, &length) : NULL;
        pending=is_mac(model)?MAC:
                model && !strncmp(model,"iPhone",6)?IPHONE:
                model && !strncmp(model,"iPad",4)?IPAD:PHONE;
        puts(pending==MAC ? "[single-view] setup Mac" :
             pending==IPAD ? "[single-view] setup iPad" : "[single-view] setup mobile/default");
    }
    return value;
}
API void plist_dict_set_item(Obj dict,const char *key,Obj val) {
    /* The renderer can already be running on a repeated audio SETUP. */
    if (key && !strcmp(key,"dataPort")) screen_mode=NONE;
    if (key && !strcmp(key,"txtAirPlay")) pending=NONE;
    /* Keep the original Mac HD codec offer. When both decoders are
     * available, mobile clients can already pick HEVC on the first try.
     * Do not touch the separate per-display features field (value 14). */
    if (pending==MAC && key && !strcmp(key,"features") && val) {
        U64 f=0;
        plist_get_uint_val(val,&f);
        if (f & (1UL<<42)) plist_set_uint_val(val,f & ~(1UL<<42));
    }
    /* A later GET /info without a new SETUP must not replace the
     * negotiated profile of the stream that is starting or playing.
     * A SETUP missing "model" still selects PHONE in the lookup above. */
    if (pending!=NONE && key && !strcmp(key,"displays")) {
        Obj display=plist_array_get_item(val,0);
        Obj w=display?lookup(display,"widthPixels"):NULL;
        Obj h=display?lookup(display,"heightPixels"):NULL;
        Obj logical=display?lookup(display,"height"):NULL;
        Obj limit=display?lookup(display,"maxFPS"):NULL;
        U64 width=0,height=0;
        if (w && h) {plist_get_uint_val(w,&width);plist_get_uint_val(h,&height);}
        int standard=width==1280 && height==1280 && logical && limit;
        int mac=pending==MAC && standard;
        int ipad=pending==IPAD && standard;
        int mobile=pending==IPHONE?IPHONE:PHONE;
        pending=NONE;
        if (mac) {
            plist_set_uint_val(h,800);
            plist_set_uint_val(logical,800);
            plist_set_uint_val(limit,60);
        }
        /* Keep the mobile 30 fps budget and HEVC support for iPad rotation. */
        video_mode=mac?MAC:ipad?IPAD:mobile;
        puts(mac?"[single-view] info Mac 1280x800 60":
             ipad?"[single-view] info iPad 1280x1280 30":"[single-view] info mobile/default 1280x1280 30");
    }
    insert(dict,key,val);
}
static void drop(Obj obj) { if(obj) gst_object_unref(obj); }
static Obj downstream(Obj element) {
    if (!element) return NULL;
    Obj src=gst_element_get_static_pad(element,"src");
    Obj peer=src?gst_pad_get_peer(src):NULL;
    Obj result=peer?gst_pad_get_parent_element(peer):NULL;
    drop(peer);drop(src);
    return result;
}
static void undo(Obj graph,Obj before,Obj stage,Obj after) {
    gst_element_unlink(before,stage);
    gst_element_unlink(stage,after);
    setstate(stage,ST_NULL);
    gst_bin_remove(graph,stage);
    gst_element_link(before,after);
}
static Obj add_stage(Obj graph,Obj before,Obj after,const char *desc) {
    Obj stage=gst_parse_bin_from_description(desc,1,NULL);
    if (!stage) return NULL;
    if (!gst_bin_add(graph,stage)) {drop(stage);return NULL;}
    gst_element_unlink(before,after);
    if(!gst_element_link(before,stage) || !gst_element_link(stage,after)
        || !gst_element_sync_state_with_parent(stage)) {
        undo(graph,before,stage,after);
        return NULL;
    }
    return stage;
}
/* Report only negotiated dimensions, never pixel data. The separate
 * auto-rotation library still logs the crop it would have requested. */
static void caps_changed(Obj pad, Obj pspec, Obj data) {
    (void)pspec; (void)data;
    Obj caps=gst_pad_get_current_caps(pad);
    if (!caps) return;
    Obj params=gst_caps_get_structure(caps,0);
    int w=0,h=0,x=1,y=1;
    if (params && gst_structure_get_int(params,"width",&w) && gst_structure_get_int(params,"height",&h)) {
        gst_structure_get_fraction(params,"pixel-aspect-ratio",&x,&y);
        printf("[single-view] output %dx%d PAR=%d/%d\n",w,h,x,y);
    }
    gst_mini_object_unref(caps);
}
extern U64 g_signal_connect_object(Obj,const char *,void (*)(Obj,Obj,Obj),Obj,int);
extern unsigned int g_timeout_add_full(int,unsigned int,Bool (*)(Obj),Obj,void (*)(Obj));
extern Obj g_object_get_data(Obj,const char *);
extern void g_object_set_data(Obj,const char *,Obj);
extern int open(const char *,int,...);
extern long read(int,void *,U64);
extern int close(int);
extern long strtol(const char *,char **,int);
static const char rot_data[]="view-active-orientation";
static int axis(const char *path,int *v) {
    int fd=open(path,0); if(fd<0) return 0;
    char s[24];
    long n=read(fd,s,sizeof s-1);close(fd);
    if(n<1) return 0;
    s[n]=0;
    char *tail;
    long value=strtol(s,&tail,10);
    if (tail==s || value < -2048 || value>2048) return 0;
    *v=(int)value;return 1;
}
/* The vendor rotation module keeps the last prepared flip element. In
 * dual-codec mode it is the HEVC one, even during AVC playback. Recheck
 * only the active AVC flip, never the standby pipe or input video frames. */
static void orient_avc(Obj flip) {
    int x=0,y=0;
    if (axis("/run/user/1000/uxplay-rotation-override",&x)) return;
    if (!axis("/sys/bus/iio/devices/iio:device0/in_accel_x_raw",&x) ||
        !axis("/sys/bus/iio/devices/iio:device0/in_accel_y_raw",&y)) return;
    int ax=x<0?-x:x,ay=y<0?-y:y;
    if ((ax<330 && ay<330) || (ax-ay<110 && ay-ax<110)) return;
    int current=0,want=ay>ax?(y<0?1:3):0;
    g_object_get(flip,"video-direction",&current,NULL);
    if (want!=current) {
        g_object_set(flip,"video-direction",want,NULL);
        printf("[single-view] active AVC rotation=%d\n",want);
    }
}
static int update_avc(Obj flip) {
    int state=0;
    gst_element_get_state(flip,&state,NULL,0);
    if (state<PAUSED) {g_object_set_data(flip,rot_data,NULL);return 0;}
    orient_avc(flip);return 1;
}
/* Limit the zoom to an upright tall phone on an upright View. Crop after
 * rotation, before the hardware viewport scales the picture. Leave the
 * wider landscape, tablet, Mac and unknown sender profiles intact. */
static void frame_phone(Obj pad,Obj pspec,Obj crop) {
    (void)pspec;
    Obj caps=gst_pad_get_current_caps(pad);
    if(!caps) return;
    Obj params=gst_caps_get_structure(caps,0);
    Obj flip=gst_pad_get_parent_element(pad);
    int w=0,h=0,dir=0,l=0,r=0;
    if(flip) g_object_get(flip,"video-direction",&dir,NULL);
    drop(flip);
    if (params && gst_structure_get_int(params,"width",&w) && gst_structure_get_int(params,"height",&h)
        && (dir==1 || dir==3) && w>=800 && w<=4096 && !(w&1) && h>0 && h<=w/2) {
        /* I420 needs a chroma stride of half the luma stride for wl_shm.
         * Width 1124 fails on the View, 1128 and 1120 both present correctly.
         * Align the kept width, not the individual margins. */
        int top=2*((w*48+640)/1280);
        int kept=8*((w*141+640)/1280);
        int bottom=w-kept-top;
        l=dir==1?bottom:top;
        r=dir==1?top:bottom;
    }
    gst_mini_object_unref(caps);
    int old_l=0,old_r=0;
    g_object_get(crop,"left",&old_l,"right",&old_r,NULL);
    if(old_l!=l || old_r!=r) {
        g_object_set(crop,"left",l,"right",r,NULL);
        printf("[single-view] phone framing rotated left=%d right=%d\n",l,r);
    }
}
/* A landscape 1280x894 iPad on a landscape View fits at 1199x800
 * after removing 20 source rows per edge. Aim for 3:2, but never
 * zoom a wider video or cut more than 1/64 of the long side per edge.
 * Crop in pairs for 4:2:0. Returning to portrait clears both margins. */
static void frame_ipad(Obj pad,Obj pspec,Obj crop) {
    (void)pspec;
    Obj caps=gst_pad_get_current_caps(pad);
    if (!caps) return;
    Obj params=gst_caps_get_structure(caps,0);
    Obj flip=gst_pad_get_parent_element(pad);
    int w=0,h=0,dir=-1,edge=0,top=0,bottom=0;
    if (flip) g_object_get(flip,"video-direction",&dir,NULL);
    drop(flip);
    if (params && (dir==0 || dir==2) &&
        gst_structure_get_int(params,"width",&w) && gst_structure_get_int(params,"height",&h) &&
        w>h && h>0 && w<=4096 && !(h&1) && 3*h>2*w) {
        edge=2*((3*h-2*w+6)/12);
        int limit=2*(w/128);
        if (edge>limit) edge=limit;
    }
    gst_mini_object_unref(caps);
    g_object_get(crop,"top",&top,"bottom",&bottom,NULL);
    if (top!=edge || bottom!=edge) {
        g_object_set(crop,"top",edge,"bottom",edge,NULL);
        printf("[single-view] iPad framing top=%d bottom=%d\n",edge,edge);
    }
}
/* If sender and receiver rotate together, the output caps can remain
 * identical. Re-evaluate on either change, but never apply a new crop to
 * stale pre-rotation dimensions. The output caps handler covers a real
 * size change. No callbacks are installed on buffers. */
static const char tablet_crop[]="view-tablet-crop";
static void mobile_direction(Obj flip,Obj pspec,Obj crop) {
    Obj in=gst_element_get_static_pad(flip,"sink"),out=gst_element_get_static_pad(flip,"src");
    Obj a=in?gst_pad_get_current_caps(in):NULL,b=out?gst_pad_get_current_caps(out):NULL;
    Obj src=a?gst_caps_get_structure(a,0):NULL,dst=b?gst_caps_get_structure(b,0):NULL;
    int w=0,h=0,x=0,y=0,dir=0;
    g_object_get(flip,"video-direction",&dir,NULL);
    int swap=dir==1 || dir==3;
    if (src && dst && gst_structure_get_int(src,"width",&w) && gst_structure_get_int(src,"height",&h)
        && gst_structure_get_int(dst,"width",&x) && gst_structure_get_int(dst,"height",&y)
        && x==(swap?h:w) && y==(swap?w:h)) {
        if (g_object_get_data(crop,tablet_crop)) frame_ipad(out,pspec,crop);
        else frame_phone(out,pspec,crop);
    }
    if (a) gst_mini_object_unref(a);
    if (b) gst_mini_object_unref(b);
    drop(in);drop(out);
}
static void mobile_input(Obj pad,Obj pspec,Obj crop) {
    Obj flip=gst_pad_get_parent_element(pad);
    if (flip) mobile_direction(flip,pspec,crop);
    drop(flip);
}
static void prepare_orientation(Obj graph,Obj decoder,int mode,int repeat) {
    Obj flip=gst_bin_get_by_name(graph,"autoflip");
    if(!flip) return;
    Obj factory=gst_element_get_factory(decoder);
    char *codec=factory?gst_object_get_name(factory):NULL;
    if (codec && !strcmp(codec,"avdec_h264") && !g_object_get_data(flip,rot_data)) {
        orient_avc(flip);
        g_object_set_data(flip,rot_data,flip);
        g_timeout_add_full(0,400,update_avc,gst_object_ref(flip),drop);
    }
    g_free(codec);
    if((mode==IPHONE || mode==IPAD) && !repeat) {
        Obj crop=gst_bin_get_by_name(graph,"ts_crop");
        Obj before=gst_element_get_static_pad(flip,"src");
        if(crop && before) {
            g_signal_connect_object(before,"notify::caps",mode==IPAD?frame_ipad:frame_phone,crop,0);
            if (mode==IPAD) g_object_set_data(crop,tablet_crop,crop);
            g_signal_connect_object(flip,"notify::video-direction",mobile_direction,crop,0);
            Obj input=gst_element_get_static_pad(flip,"sink");
            if (input) g_signal_connect_object(input,"notify::caps",mobile_input,crop,0);
            drop(input);
        }
        drop(crop);drop(before);
    }
    drop(flip);
}
/* Both Mac sinks schedule the same PTS one 60 Hz tick earlier than the
 * original +6.667 ms. With two frame workers the live sink reports ~48 ms
 * before offset on View. The audio sink has a separate playout buffer.
 * Keep sink clock sync and the sender's variable frame intervals. */
#define MAC_TS_OFFSET_NS "-10000000"

/* Opt-in for a calibrated compositor that misses refresh deadlines when
 * uploading shared-memory RGB. drm-device is construct-only. Stage the
 * replacement at READY, with a bounded, non-leaky queue after conversion.
 * Keep the original sink if this particular output is not available. */
extern const char *getenv(const char *);
extern int access(const char *,int);
static void mac_output(Obj graph,Obj before,Obj sink) {
    const char *option=getenv("THINKSMART_AIRPLAY_MAC_DMA");
    if (!option || strcmp(option,"1") || access("/dev/dri/card0",6)) return;
    Obj factory=gst_element_get_factory(sink);
    char *name=factory?gst_object_get_name(factory):NULL;
    int wayland=name && !strcmp(name,"waylandsink");
    g_free(name);
    if (!wayland) return;
    Obj err=NULL;
    Obj stage=gst_parse_bin_from_description(
        "queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 ! "
        "waylandsink name=ts_mac_screen drm-device=/dev/dri/card0 fullscreen=true "
        "ts-offset=" MAC_TS_OFFSET_NS " max-lateness=-1 qos=false enable-last-sample=false sync=true",1,&err);
    if (err) {g_error_free(err);drop(stage);return;}
    if (!stage) return;
    if (!gst_bin_add(graph,stage)) {drop(stage);return;}
    if (gst_element_sync_state_with_parent(stage)) {
        gst_element_unlink(before,sink);
        if (gst_element_link(before,stage)) {
            if (gst_bin_remove(graph,sink)) {
                setstate(sink,ST_NULL);
                puts("[single-view] Mac DMA display active");
                return;
            }
            gst_element_unlink(before,stage);
        }
        gst_element_link(before,sink);
    }
    setstate(stage,ST_NULL);
    gst_bin_remove(graph,stage);
}
/* Keep all four HEVC frame workers for complex scenes. Without a rate
 * in the input caps, libav estimated 25 fps on View. Use the negotiated
 * 30 for latency accounting only, preserving every PTS. On M10 the target
 * is 4 x 33.33 ms + 15 ms Wayland deadline + 23.33 ms = ~172 ms. */
#define IPAD_TS_OFFSET_NS "23333333"
static void ipad_hevc(Obj graph,Obj decoder) {
    Obj fix=gst_bin_get_by_name(graph,"fixpar");
    Obj next=downstream(fix),sink=downstream(next);
    if (!sink && next) sink=gst_object_ref(next);
    Obj factory=sink?gst_element_get_factory(sink):NULL;
    char *name=factory?gst_object_get_name(factory):NULL;
    if (name && !strcmp(name,"waylandsink")) {
        long offset=0;
        int state=0,workers=0;
        g_object_get(sink,"ts-offset",&offset,NULL);
        g_object_get(decoder,"max-threads",&workers,NULL);
        gst_element_get_state(graph,&state,NULL,0);
        Obj parser=gst_bin_get_by_name(graph,"ts_parser"),peer=downstream(parser);
        if (state==READY && offset==40000000L && workers==4 && peer==decoder &&
            add_stage(graph,parser,decoder,"capssetter join=true replace=false caps=video/x-h265,framerate=30/1")) {
            gst_util_set_object_arg(sink,"ts-offset",IPAD_TS_OFFSET_NS);
            puts("[single-view] iPad HEVC 4 frame threads, ts-offset=" IPAD_TS_OFFSET_NS);
        }
        drop(peer);drop(parser);
    }
    g_free(name);
    drop(sink);drop(next);drop(fix);
}
/* GStreamer may pass through PAUSED repeatedly on a live graph. Attach the
 * crop and reporting callbacks only once per graph, and keep the active
 * decoder independent of other clients' later discovery requests. */
static const char configured[]="thinksmart-view-configured";
static char mac_display,ipad_display;
static _Atomic int active_mode;
static void configure(Obj graph, int mode) {
    if (mode==NONE) return;
    Obj decoder=gst_bin_get_by_name(graph,"ts_decoder");
    if (!decoder) return;
    int repeat=g_object_get_data(graph,configured)!=NULL;
    /* The orientation timer disarms on READY and must be rearmed on reuse. */
    prepare_orientation(graph,decoder,mode,repeat);
    if (repeat) {drop(decoder);return;}
    g_object_set_data(graph,configured,mode==IPAD ? &ipad_display : graph);
    Obj final=gst_bin_get_by_name(graph,"fixpar");
    Obj pad=final?gst_element_get_static_pad(final,"src"):NULL;
    if (pad) g_signal_connect_data(pad,"notify::caps",caps_changed,NULL,NULL,0);
    drop(pad);drop(final);
    if (mode!=MAC) {
        /* H.264 keeps the original low-latency slice setting.
         * HEVC, including single-slice streams, uses four frame workers. */
        Obj factory=gst_element_get_factory(decoder);
        char *codec=factory?gst_object_get_name(factory):NULL;
        if (codec && !strcmp(codec,"avdec_h265")) {
            gst_util_set_object_arg(decoder,"thread-type","frame");
            if (mode==IPAD) ipad_hevc(graph,decoder);
        }
        g_free(codec);
        drop(decoder);
        return;
    }
    Obj parser=gst_bin_get_by_name(graph,"ts_parser");
    Obj fix=gst_bin_get_by_name(graph,"fixpar");
    Obj scale=downstream(fix), sink=downstream(scale), peer=downstream(parser);
    /* Older View builds connect fixpar directly to the Wayland sink. */
    if (scale && !sink) sink=gst_object_ref(scale);
    int state=0;
    gst_element_get_state(graph,&state,NULL,0);
    if(state==READY && decoder==peer && sink && fix && parser) {
        Obj factory=gst_element_get_factory(decoder);
        char *codec=factory?gst_object_get_name(factory):NULL;
        int hevc=codec && !strcmp(codec,"avdec_h265");
        g_free(codec);
        Obj rate=add_stage(graph,parser,decoder,hevc?
            "capssetter join=true replace=false caps=video/x-h265,framerate=60/1":
            "capssetter join=true replace=false caps=video/x-h264,framerate=60/1");
        Obj rgb=rate?add_stage(graph,fix,scale,"videoconvert n-threads=3 dither=none ! capsfilter caps=video/x-raw,format=BGRx,colorimetry=sRGB"):NULL;
        if (rate && rgb) {
            gst_util_set_object_arg(decoder,"thread-type","frame");
            g_object_set(decoder,"max-threads",2,NULL);
            gst_util_set_object_arg(sink,"ts-offset",MAC_TS_OFFSET_NS);
            mac_output(graph,scale==sink?rgb:scale,sink);
            g_object_set_data(graph,configured,&mac_display);
            puts("[single-view] native Mac graph ready, 2 frame threads, sRGB, ts-offset=" MAC_TS_OFFSET_NS);
        } else {
            if (rate) undo(graph,parser,rate,decoder);
            puts("[single-view] Mac graph insertion failed");
        }
    }
    else if (state==READY && decoder==peer) puts("[single-view] missing display output");
    drop(peer);drop(sink);drop(scale);drop(fix);drop(parser);drop(decoder);
}
/* UxPlay creates independent audio pipelines before the client is known.
 * Change only its synced AAC-ELD mirror sink, before opening the stream.
 * Mac keeps its shorter buffer. iPad keeps the full buffer and advances
 * playout by 40 ms, cancelling the receiver's default +40 ms for AAC.
 * Restore only settings owned by this module on a reused pipeline. */
#define DEFAULT_BUFFER_US 200000L
#define MAC_BUFFER_US 90000L
#define IPAD_AUDIO_OFFSET_NS (-40000000L)
static void mirror_audio(Obj graph,int mode) {
    static const char adjusted[]="thinksmart-mirror-audio";
    static char mac_buffer,ipad_offset;
    Obj previous=g_object_get_data(graph,adjusted);
    if (mode==NONE && !previous) return;
    int current=0;
    gst_element_get_state(graph,&current,NULL,0);
    if (current>READY) return;
    Obj src=gst_bin_get_by_name(graph,"audio_source");
    if (!src) return;
    Obj caps=NULL;
    g_object_get(src,"caps",&caps,NULL);
    drop(src);
    Obj eld=gst_caps_from_string("audio/mpeg,mpegversion=4,channels=2,rate=44100,"
                                "stream-format=raw,codec_data=(buffer)f8e85000");
    int match=caps && eld && gst_caps_is_equal(caps,eld);
    if (caps) gst_mini_object_unref(caps);
    if (eld) gst_mini_object_unref(eld);
    if (!match && !previous) return;
    Obj sink=gst_bin_get_by_name(graph,"volume");
    for (int i=0;sink && i<4;i++) {
        Obj next=downstream(sink);
        if (!next) break;
        drop(sink);sink=next;
    }
    if (!sink) return;
    Obj factory=gst_element_get_factory(sink);
    char *name=factory?gst_object_get_name(factory):NULL;
    if (name && !strcmp(name,"pulsesink")) {
        long buffer=0,offset=0;
        int sync=0;
        g_object_get(sink,"buffer-time",&buffer,"sync",&sync,"ts-offset",&offset,NULL);
        if (previous==&mac_buffer && buffer==MAC_BUFFER_US) {
            buffer=DEFAULT_BUFFER_US;
            g_object_set(sink,"buffer-time",buffer,NULL);
        } else if (previous==&ipad_offset && offset==IPAD_AUDIO_OFFSET_NS) {
            offset=0;
            g_object_set(sink,"ts-offset",offset,NULL);
        }
        if (previous) g_object_set_data(graph,adjusted,NULL);
        if (mode==MAC && match && sync && buffer==DEFAULT_BUFFER_US && !offset) {
            g_object_set(sink,"buffer-time",MAC_BUFFER_US,NULL);
            g_object_set_data(graph,adjusted,&mac_buffer);
            puts("[single-view] Mac AAC-ELD buffer 90 ms");
        } else if (mode==IPAD && match && sync && buffer==DEFAULT_BUFFER_US && !offset) {
            g_object_set(sink,"ts-offset",IPAD_AUDIO_OFFSET_NS,NULL);
            g_object_set_data(graph,adjusted,&ipad_offset);
            puts("[single-view] iPad AAC-ELD audio ts-offset=-40000000");
        }
    }
    g_free(name);drop(sink);
}
API int gst_element_set_state(Obj element,int state) {
    if (!element || !g_type_check_instance_is_a(element,gst_pipeline_get_type()))
        return setstate(element,state);
    if (state==PAUSED) configure(element,video_mode);
    Obj tag=g_object_get_data(element,configured);
    if (tag && state<=READY) active_mode=NONE;
    if (!tag && state==PLAYING) {
        int active=active_mode,selected=video_mode;
        /* The first AAC SETUP can precede video. Never borrow an active
         * screen's latency settings for a separate AirPlay audio stream. */
        int mode=screen_mode;
        screen_mode=NONE;
        if (mode!=selected || (active!=NONE && active!=mode)) mode=NONE;
        mirror_audio(element,mode==IPAD || mode==MAC ? mode : NONE);
    }
    int rc=setstate(element,state);
    if (tag && state>=PAUSED)
        active_mode=!rc ? NONE : tag==&mac_display ? MAC : tag==&ipad_display ? IPAD : PHONE;
    return rc;
}
