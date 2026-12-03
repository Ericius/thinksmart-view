alsa_monitor = alsa_monitor or {}
alsa_monitor.rules = alsa_monitor.rules or {}

-- Select UCM HiFi directly at card initialization so ACP never auto-probes pro-audio (hw:0,4).
table.insert(alsa_monitor.rules, {
  matches = {
    {
      { "device.name", "equals", "alsa_card.platform-c051000.sound-card" },
    },
  },
  apply_properties = {
    ["api.acp.auto-profile"] = false,
    ["device.profile"] = "HiFi",
  },
})

-- Permanently disable duplicate Compress-Offload card (alsa_card.comprC0) so PipeWire never
-- opens hw:cd18781y,1 capture PCM (which wedges Qualcomm q6asm DSP with error 0x9 until reboot).
table.insert(alsa_monitor.rules, {
  matches = {
    { { "device.name", "equals", "alsa_card.comprC0" } },
    { { "device.api", "equals", "alsa:compressed" } },
  },
  apply_properties = {
    ["device.disabled"] = true,
    ["api.acp.auto-profile"] = false,
    ["device.profile"] = "off",
  },
})
