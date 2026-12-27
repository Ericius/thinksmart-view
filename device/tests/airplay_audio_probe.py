"""Check negotiation, framing and audio isolation with no display or audio output."""

from __future__ import annotations

import ctypes as c
import time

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
    boolean = api("plist_new_bool", Ptr, c.c_uint8)
    uint = api("plist_get_uint_val", None, Ptr, c.POINTER(c.c_uint64))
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
        for field, expected in ((b"heightPixels", 800 if model.startswith(b"Mac") else 1280),
                                (b"maxFPS", 60 if model.startswith(b"Mac") else 30)):
            value = c.c_uint64()
            uint(read(display, field), c.byref(value))
            assert value.value == expected, (model, field, value.value, expected)
        free(request)

    def mirror(model, *, hevc=False, offset=None):
        negotiate(model)
        pipeline = (b"appsrc is-live=true ! h264parse name=ts_parser ! avdec_h264 name=ts_decoder "
                    b"max-threads=4 thread-type=slice ! queue ! videoflip name=autoflip "
                    b"! videocrop name=ts_crop ! capssetter name=fixpar ! videoscale ! fakesink")
        if offset is not None:
            pipeline = pipeline.replace(b"fakesink", f"waylandsink name=screen ts-offset={offset}".encode())
        video = parse(pipeline.replace(b"h264", b"h265") if hevc else pipeline, None)
        if offset is not None:
            screen = find(video, b"screen")
            # Test the real property with no Wayland display or visible surface.
            if not screen or not lock(screen, 1):
                raise RuntimeError("Cannot isolate Wayland")
        assert video and state(video, 2) and state(video, 3)
        if offset is not None:
            value = c.c_int64()
            get(screen, b"ts-offset", c.byref(value), None)
            unref(screen)
            adjusted = model.startswith(b"iPad") and hevc and offset == 40_000_000
            assert value.value == (23_333_333 if adjusted else offset), (model, hevc, offset, value.value)
        if hevc:
            decoder = find(video, b"ts_decoder")
            count = Int()
            get(decoder, b"max-threads", c.byref(count), None)
            unref(decoder)
            assert count.value == 4, (model, count.value)
        return video

    def close(pipeline):
        assert state(pipeline, 1)
        unref(pipeline)

    def check_framing(model):
        # Change sender geometry and receiver orientation on the same graph.
        video = parse(b"videotestsrc pattern=black is-live=true name=ts_decoder "
                      b"! capsfilter name=size ! videoflip name=autoflip ! videocrop name=ts_crop "
                      b"! capssetter name=fixpar caps=video/x-raw,pixel-aspect-ratio=1/1 "
                      b"! fakesink name=out sync=false", None)
        assert video and state(video, 2)
        negotiate(model)
        size, flip, crop, out = (find(video, name) for name in (b"size", b"autoflip", b"ts_crop", b"out"))
        sink = api("gst_element_get_static_pad", Ptr, Ptr, Str)(out, b"sink")
        current = api("gst_pad_get_current_caps", Ptr, Ptr)
        struct = api("gst_caps_get_structure", Ptr, Ptr, Int)
        integer = api("gst_structure_get_int", Int, Ptr, Str, c.POINTER(Int))
        started = False
        try:
            for w, h, rotation, edge in ((1280, 894, 0, 20), (894, 1280, 0, 0),
                                         (1280, 894, 0, 20), (1280, 894, 1, 0),
                                         (1280, 960, 0, 20), (1280, 720, 0, 0)):
                if not model.startswith(b"iPad"):
                    edge = 0
                expected = (h, w) if rotation else (w, h - 2 * edge)
                spec = caps(f"video/x-raw,format=I420,width={w},height={h},framerate=30/1".encode())
                put(size, b"caps", Ptr(spec), None)
                release(spec)
                put(flip, b"video-direction", Int(rotation), None)
                if not started:
                    assert state(video, 3) and state(video, 4)
                    started = True
                deadline = time.monotonic() + 2
                actual = ()
                while time.monotonic() < deadline:
                    sample = current(sink)
                    if sample:
                        x, y = Int(), Int()
                        assert integer(struct(sample, 0), b"width", c.byref(x))
                        assert integer(struct(sample, 0), b"height", c.byref(y))
                        release(sample)
                        actual = (x.value, y.value)
                        if actual == expected:
                            break
                    time.sleep(.015)
                assert actual == expected, (model, w, h, rotation, actual, expected)
                for side in (b"top", b"bottom", b"left", b"right"):
                    value = Int()
                    get(crop, side, c.byref(value), None)
                    assert value.value == (edge if side in (b"top", b"bottom") else 0), (model, side, value.value)
        finally:
            close(video)
            for item in (sink, size, flip, crop, out):
                unref(item)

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

    def using_screen(flag):
        request = new()
        write(request, b"usingScreen", boolean(flag))
        assert read(request, b"usingScreen")
        free(request)

    def expect(pipeline, expected, fmt=eld, *, screen=None, offset=0):
        src, out, spec = find(pipeline, b"audio_source"), find(pipeline, b"out"), caps(fmt)
        assert src and out and spec
        put(src, b"caps", Ptr(spec), None)
        release(spec)
        if screen is not None:
            using_screen(screen)
        assert state(pipeline, 4)
        value = c.c_int64()
        get(out, b"buffer-time", c.byref(value), None)
        assert value.value == expected, (fmt, expected, value.value)
        get(out, b"ts-offset", c.byref(value), None)
        assert value.value == offset, (fmt, offset, value.value)
        unref(src)
        unref(out)
        assert state(pipeline, 1)

    mac = b"MacBookPro18,3"
    for model in (b"iPad14,3", b"iPhone17,1", b"Unknown"):
        check_framing(model)
        for hevc in (True, False):
            close(mirror(model, hevc=hevc, offset=40_000_000))
    close(mirror(b"iPad14,3", hevc=True, offset=18_000_000))
    print("IPAD_FRAMING_OK")
    shared = audio()
    ipad = b"iPad14,3"
    negotiate(ipad)
    # AAC may start before the video decoder. Do not advance audio-only playback.
    expect(shared, 200_000, screen=True, offset=-40_000_000)
    expect(shared, 200_000)
    expect(shared, 200_000, screen=False)
    using_screen(True)
    response = new()
    write(response, b"dataPort", number(7000))
    free(response)
    expect(shared, 200_000)
    for option, expected, offset in ((b"sync=false", 200_000, 0),
                                     (b"buffer-time=65000", 65_000, 0),
                                     (b"ts-offset=12000000", 200_000, 12_000_000),
                                     (b"ts-offset=-40000000", 200_000, -40_000_000)):
        stream = audio(option)
        expect(stream, expected, screen=True, offset=offset)
        expect(stream, expected, screen=False, offset=offset)
        close(stream)
    negotiate(mac)
    expect(shared, 200_000)
    for _ in range(8):
        video = mirror(mac)
        expect(shared, 90_000, screen=True)
        for fmt in (b"audio/x-alac", b"audio/x-raw", aac + b"1210"):
            expect(shared, 200_000, fmt)
        expect(shared, 90_000)
        close(video)
        expect(shared, 200_000)
        video = mirror(b"iPhone17,1", hevc=True)
        expect(shared, 200_000, screen=True)
        negotiate(ipad)
        expect(shared, 200_000, screen=True)
        negotiate(mac)  # Another discovery cannot switch an active phone.
        expect(shared, 200_000)
        close(video)
        video = mirror(ipad, hevc=True)
        expect(shared, 200_000, screen=True, offset=-40_000_000)
        for fmt in (b"audio/x-alac", b"audio/x-raw", aac + b"1210"):
            expect(shared, 200_000, fmt, screen=True)
        expect(shared, 200_000, screen=False)
        expect(shared, 200_000, screen=True, offset=-40_000_000)
        close(video)
    expect(shared, 200_000)
    print("IPAD_AUDIO_OFFSET_OK")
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
