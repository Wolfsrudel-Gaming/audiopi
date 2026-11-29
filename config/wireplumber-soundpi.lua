-- Soundpi: PipeWire der Desktop-Sitzung soll den WM8960 nicht belegen. WirePlumber 0.4.x
table.insert(alsa_monitor.rules, {
  matches = { { { "device.name", "matches", "alsa_card.*wm8960*" } } },
  apply_properties = { ["device.disabled"] = true },
})
