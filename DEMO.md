# Two-station walk • operator card

Install once and verify the shared trusted URL using [README](README.md). Mark two separated laptop positions A and B, a shared midpoint, and one phone position near each laptop. Keep laptop lids, orientation and phone power fixed. Use a consenting team’s devices only. Rehearse the two-room walk at each venue before presenting.

## Two-minute setup after installation

1. **0–30 s** · Open Track on laptop A. Name both rooms and optionally mark B restricted. Enter the existing Service UUID under **Use an existing nRF Connect beacon**, or copy the new public UUID from Setup after creating the asset.
2. **30–60 s** · On Android, enable Bluetooth, grant Nearby devices in [nRF Connect](https://play.google.com/store/apps/details?id=no.nordicsemi.android.mcp) and check Advertiser support. Add a set with **Advertising data → Service UUID** containing that one 128-bit value. Omit name, service data, scan response, GATT and manufacturer fields. Prefer legacy non-connectable, balanced rate, 250–500 ms if offered. Start and keep awake. Labels and handset support require on-device verification. [Nordic](https://www.nordicsemi.com/Products/Development-tools/nRF-Connect-for-mobile) and [Android](https://developer.android.com/reference/android/bluetooth/le/AdvertiseData.Builder#addServiceUuid(android.os.ParcelUuid)) describe the capabilities.
3. **60–100 s** · Setup → Invite. Issue separate lab-a and lab-b receiver codes. Run each [station command](README.md#local-live-rehearsal) on its own laptop. Enter the same origin and each code privately. Match request IDs and approve. Generate Viewer access, scan its join QR on iPhone or enter the code manually and approve. Codes expire in two minutes.
4. **100–120 s** · Check both consoles against the dashboard. Each needs five matches spanning five seconds within 15 seconds, one under three seconds old and three in the last seven seconds. Check the median interval.

**Before presenting, allow extra calibration and rehearsal time.** Stop just the Android advertising set. Confirm both readings age through 5 s and 15 s while the dashboard remains connected. Restart and wait for fresh readings. Under **Check**, collect 15 s each at midpoint, near A, near B and on separate return visits to A then B. Move before pressing **Start measurement**. If room separation fails, demonstrate signal and proximity. Reset placement after moving hardware. A receiver restart needs a new code and recalibration.

**One-laptop rehearsal** · Under **Check → Calibrate proximity by receiver**, measure near the laptop and at the far edge of its room for eight seconds each. Walk between these points to demonstrate Near, Medium and Far. A single laptop leaves the room unknown.

| Device | Can demonstrate after checks | If blocked |
|---|---|---|
| Android | Advertiser, no pairing or Wi-Fi needed for BLE | No advertising or no match → check permissions, payload size and UUID placement. Use explicit camera mode only if available. |
| Windows A / B | Station RSSI, then nearest-zone estimate with two calibrated stations | Radio off or missing → check Bluetooth and driver. Denied → check privacy/policy. Busy → close other scanners. One station → signal only. |
| iPhone Safari | Read-only shared decisions | HTTPS failure → check DNS, chain and approved LAN. Network loss → observe age, restore connectivity and wait for fresh readings. |
| Camera fallback | Confirmed line-of-sight sightings only | Denied → allow this site. Missing or busy → check shutter, driver or other apps. If unavailable, stop the demo or explicitly show labelled replay. |

**Camera walk** · Stop advertising. Choose Try camera checkpoints. Join and approve A and B in separate foreground browser windows on their respective laptops, with a separate host tab. Join Android as Visual tag. Show the tag, start each camera and face the bright phone squarely toward A, tilt to remove glare, cover it for over five seconds, then show it at B. Repeat in reverse. Check overlap and restricted B. Tags can be copied. Keep frames local.

## 60–90 second script

Show the viewer, name the asset and point to both signal traces. Walk A → B, holding briefly in each room. Explain that less-negative dBm means stronger signal. Similar signals can leave the room uncertain. Stop advertising, wait for Signal Lost, restore the advertiser and return to A. Open **Movement history** to show the transitions and how much time was confirmed in each room. For cameras, show each checkpoint and explain the unseen gap. Stop the source, stop cameras or press Ctrl+C, then End session.

## Observer log

Repeat three A → B → A passes per viable source. Use one observer clock or recording. Write down arrival, confirmation and display times independently. Leave the estimator unchanged. Use this table once per source. No passes recorded yet.

| Source / pass | Arrivals A/B/A | Confirmed / displayed | Missed / wrong | Unknown intervals | Evidence |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
