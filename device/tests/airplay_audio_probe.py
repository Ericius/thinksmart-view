"""Run in an isolated, preloaded View process. Never connect an audio output."""

from __future__ import annotations

import ctypes as c

lib = c.CDLL(None)
Ptr, Int, Str = c.c_void_p, c.c_int, c.c_char_p


def api(name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn


def check():
    api("gst_init", None, Ptr, Ptr)(None, None)
    parse = api("gst_parse_launch", Ptr, Str, Ptr)
    find = api("gst_bin_get_by_name", Ptr, Ptr, Str)
    state = api("gst_element_set_state", Int, Ptr, Int)
    lock = api("gst_element_set_locked_state", Int, Ptr, Int)
    unref = api("gst_object_unref", None, Ptr)
    get = api("g_object_get", None, Ptr, Str)
    put = api("g_object_set", None, Ptr, Str)
    caps = api("gst_caps_from_string", Ptr, Str)
    release = api("gst_mini_object_unref", None, Ptr)
    new = api("plist_new_dict", Ptr)
    read = api("plist_dict_get_item", Ptr, Ptr, Str)
    write = api("plist_dict_set_item", None, Ptr, Str, Ptr)
    number = api("plist_new_uint", Ptr, c.c_uint64)
    text = api("plist_new_string", Ptr, Str)
    array = api("plist_new_array", Ptr)
    append = api("plist_array_append_item", None, Ptr, Ptr)
    free = api("plist_free", None, Ptr)

    def negotiate(model):
        request, display, entries = new(), new(), array()
        write(request, b"model", text(model))
        assert read(request, b"model")
        for name, value in ((b"widthPixels", 1280), (b"heightPixels", 1280),
                            (b"height", 1280), (b"maxFPS", 30)):
            write(display, name, number(value))
        append(entries, display)
        write(request, b"displays", entries)
        free(request)

    def mirror(model):
        negotiate(model)
        video = parse(b"appsrc is-live=true ! h264parse name=ts_parser ! avdec_h264 name=ts_decoder "
                      b"! queue ! videoflip name=autoflip ! videocrop name=ts_crop "
                      b"! capssetter name=fixpar ! videoscale ! fakesink", None)
        assert video and state(video, 2) and state(video, 3)
        return video

    def close(pipeline):
        assert state(pipeline, 1)
        unref(pipeline)

    def audio(options=b""):
        pipeline = parse(b"appsrc name=audio_source format=time is-live=true ! audioconvert ! "
                         b"audioresample ! volume name=volume ! level ! pulsesink name=out " + options, None)
        assert pipeline
        output = find(pipeline, b"out")
        # Keep pulsesink in NULL even when the rest of the pipeline starts.
        if not output or not lock(output, 1):
            raise RuntimeError("Cannot isolate PulseAudio")
        unref(output)
        return pipeline

    aac = b"audio/mpeg,mpegversion=4,channels=2,rate=44100,stream-format=raw,codec_data=(buffer)"
    eld = aac + b"f8e85000"

    def expect(pipeline, expected, fmt=eld):
        src, out, spec = find(pipeline, b"audio_source"), find(pipeline, b"out"), caps(fmt)
        assert src and out and spec
        put(src, b"caps", Ptr(spec), None)
        release(spec)
        assert state(pipeline, 4)
        value = c.c_int64()
        get(out, b"buffer-time", c.byref(value), None)
        assert value.value == expected, (fmt, expected, value.value)
        unref(src)
        unref(out)
        assert state(pipeline, 1)

    mac = b"MacBookPro18,3"
    shared = audio()
    negotiate(mac)
    expect(shared, 200_000)
    for _ in range(8):
        video = mirror(mac)
        expect(shared, 90_000)
        for fmt in (b"audio/x-alac", b"audio/x-raw", aac + b"1210"):
            expect(shared, 200_000, fmt)
        expect(shared, 90_000)
        close(video)
        expect(shared, 200_000)
        video = mirror(b"iPhone17,1")
        expect(shared, 200_000)
        negotiate(mac)  # Another discovery cannot switch an active phone.
        expect(shared, 200_000)
        close(video)
    close(shared)
    video = mirror(mac)
    for option, expected in ((b"sync=false", 200_000), (b"buffer-time=65000", 65_000),
                             (b"buffer-time=330000", 330_000)):
        stream = audio(option)
        expect(stream, expected)
        close(stream)
    close(video)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    check()
    print("AUDIO_ISOLATION_OK")
