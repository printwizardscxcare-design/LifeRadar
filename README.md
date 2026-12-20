# LifeRadar

LifeRadar is an experiment to see if Wi-Fi can detect mice moving around a home.

Four ESP32 boards measure changes in Wi-Fi signals. A dashboard shows which sensors picked up movement and when. You can label events and compare them with camera footage. Mouse detection still needs testing with real animals.

## Try the demo

The demo runs on Python 3.10 or later without any sensors.

**Start with WirelessPractice.cmd** or run `python3 wireless.py --practice`. Open the Wireless tab at http://127.0.0.1:8770/?page=radio on the same machine. Simulated packets travel over loopback. The practice database is isolated in ~/MouseRadarData/wireless-practice. Close with Ctrl+C. Run `python -m unittest -q` for offline tests.

Verified with ESP-IDF 5.5.7 on Windows using dummy credentials for the original ESP32. All 23 software tests passed on Python 3.11 and 3.15. The software pipeline runs on simulated data. ESP32 firmware is experimental. No physical field test or animal recognition accuracy is claimed. Radio links measure channel change. One disturbance may appear on several links. Do not add their counts as unique animals.

## Prepare four original ESP32 DevKitC-32E boards

1. Use a trusted 2.4 GHz WPA2-compatible network. Reserve a stable private IPv4 address for the collector. Use its actual LAN IP in place of the example. Client isolation can prevent relay to the host. Keep UDP 48740 confined to the private network. Do not port-forward it. Packets use per-device HMAC authentication with a boot challenge and sequence checks. The CSI payload is not encrypted at the application layer.
2. Install [Espressif ESP-IDF 5.5 for Windows](https://dl.espressif.com/dl/esp-idf/) or the corresponding Linux environment. Open an activated ESP-IDF terminal in this source folder. The build helper disables the optional IDF component manager for its child processes because this firmware uses only bundled components. Run the initialization once. Omit --peers to use only the four access-point paths. For optional ESP-NOW paths, all nodes must use the same primary Wi-Fi channel and be in range. A mesh may put nodes on different channels.

       python provision.py --init 192.168.1.50 --peers

3. Connect one board at a time and replace COM5 with its serial port. The prompts request the network name and password locally. Each command generates and builds a standalone IDF project, then flashes the connected device. Omit --port for build only. To inspect generated sources without compiling, use --generate-only. Label the board after each flash.

       python provision.py --board Main-A --port COM5
       python provision.py --board Main-B --port COM5
       python provision.py --board Basement-A --port COM5
       python provision.py --board Basement-B --port COM5

4. The generator writes secrets and binaries under ~/LifeRadarPrivate outside this source tree. Never share this directory, an individual firmware image, radio.json or secrets.h. They contain private credentials or keys. Keep only the Python sources and a protected copy of radio.json on the collector. Transfer that configuration privately if using a separate Pi. Store on the collector at ~/LifeRadarPrivate/radio.json and restrict access to the collector user.

       python3 wireless.py --config ~/LifeRadarPrivate/radio.json --no-browser

   On Windows use `python wireless.py --config "$HOME/LifeRadarPrivate/radio.json"` in PowerShell. On a headless Pi use an SSH tunnel from the viewing computer, replacing the user and host below. Open http://127.0.0.1:8770/?page=radio in the viewing browser.

       ssh -N -L 8770:127.0.0.1:8770 USER@PI_ADDRESS

5. Power each node with a USB charger. Wait for at least 60 valid quiet windows per path. A source MAC or channel change forces a new baseline. With fewer than ten frames per second a link cannot produce a valid observation. Test one known crossing per floor and compare with independent video. Keep antennas still. Record verified quiet and movement intervals with the Tag button. Review events and train a model separately for each path. The monitor uses the active model automatically. Wireless mode uses external video review. The automatic Tapo snapshot option below is specific to the serial logger.
6. Start with one board and add the others one at a time. Verify each router path. Peers use a single direction per pair, with the lower-index board transmitting to higher-index receivers. There are at most six peer paths. On Floor plan place a TX marker at the router and RX at the board for a router path. For a peer path use the order shown in the link name. No precise tracking or whole-house coverage is guaranteed.

Wireless and serial are separate alternatives. For the wireless build use the generated firmware above. The following channel 6/11 and USB instructions apply only to the older serial mode.


# LifeRadar 0.3 | Two floors, four boards

Use HousePractice.cmd on Windows or python3 house.py --practice on Linux to launch two simulated floor feeds. The House view refreshes every three seconds. Practice uses its own house-practice directory and includes an extra synthetic profile tutorial called Practice. Choose Main-Floor or Basement for floor-specific history. Ctrl+C in the launching terminal stops both feeds.

## Board labels and firmware

| Floor | Board 1 | Board 2 | Primary channel | Zone |
| --- | --- | --- | --- | --- |
| Main floor | M-TX | M-RX | 6 | Main-Floor |
| Basement | B-TX | B-RX | 11 | Basement |

Flash each TX with csi_send and each RX with csi_recv as described below. This release expects classic ESP32-DevKitC-32E CSV firmware with channel at column 17. Set the same primary channel and sender MAC within a pair. Give each floor a different sender MAC if supported by your firmware. Example locally administered sender addresses are 02:00:00:00:00:06 and 02:00:00:00:00:0B. Check that the sender configuration and receiver filter agree. Primary channels are distinct but wide channels may overlap. Prefer 20 MHz where supported. Power TX by USB charger and connect RX by USB data cable. Start at a known crossing along a baseboard on each floor.

## Live monitoring

Install pyserial on the recording computer. Run House.cmd on Windows and enter the two ports, or use a terminal:

    python house.py --main COM5 --basement COM7

On Linux with two USB receivers use:

    python3 house.py --main /dev/ttyUSB0 --basement /dev/ttyUSB1

To avoid a long USB run use one receiver attached to the PocketTerm35 and one attached to sensor-pi. On sensor-pi install python3-serial, check the port and ensure your login can read it. From the recording host verify your existing key-based SSH login and host identity first. Substitute your actual login and hostname or Tailscale address.

    ssh USER@sensor-pi "python3 -c 'import serial' && ls /dev/ttyUSB*"
    python3 house.py --main /dev/ttyUSB0 --basement ssh:USER@sensor-pi:/dev/ttyUSB0

This optional mode runs a transient serial reader over SSH. It requires noninteractive authentication, keeps all data on the host running house.py and transmits raw CSI over the link. Network jitter can affect timing. No changes to SSH configuration are needed. For remote dashboard access follow the tunnel directions below using port 8768. Do not start two readers on one port.

## Commissioning

Power only M-TX first. Only Main-Floor should receive data. Reverse for B-TX. Then power both, wait through 60 quiet seconds, and make a controlled crossing at one location at a time. Check the other floor for false triggers. If you see Wrong channel or No recent signal, check TX power, ports, sender address, CSV layout and channel. Recalibrate after moving hardware by restarting. Each floor monitors one radio path, not the entire floor.

On Floor plan, import one image per floor. Select the matching recorded zone for both markers. Global profile names are shared. Training, reviewed events and counts are separated by zone, sender and live/practice mode. For keyboard labeling or cameras run two single-monitor commands in separate terminals instead of house.py, using the same --data directory. Start lab.py separately.

    python3 mouseradar.py --zone Main-Floor --port /dev/ttyUSB0 --channel 6 --profile Bean
    python3 mouseradar.py --zone Basement --port ssh:USER@sensor-pi:/dev/ttyUSB0 --channel 11

Create Bean before using that example. Append --camera and a camera IP to the appropriate monitor if desired. Use the same zone spelling to retain training. This is a prototype. Real boards, SSH streaming and animal recognition have not been field-tested.


# LifeRadar | Profiles, activity history and floor plans

Extract the entire folder. Requires Python 3.10+ and a current browser. All dashboard features use the Python standard library. No paid service, account or network connection is required for practice.

## Three ways to start

- Practice.cmd opens the dashboard with synthetic hamster and fan records. On Linux run python3 lab.py --practice --port 8766. Select Floor plan and Try sample layout. Practice uses ~/MouseRadarData/practice, separate from live records.
- LifeRadar.cmd opens your real local dashboard, including existing MouseRadar 0.1 logs. On Linux run python3 lab.py --port 8767. Only additive tables, indexes and a view are needed. Original observations remain unchanged. Stop the previous app and back up your existing data folder before upgrading.
- Demo.cmd runs the original synthetic terminal monitor. Its demo rows never train live models. See below for real hardware.

Keep the dashboard terminal open. Ctrl+C stops it. The URL appears in the terminal. If using a Pi without a browser, start python3 lab.py --no-browser --port 8767 on the Pi. From your computer use ssh -N -L 8767:127.0.0.1:8767 USER@PI_ADDRESS with your Pi login and open http://127.0.0.1:8767/ on the computer. Keep the port private. Use the same --data directory on the same host for logging and review. The dashboard listens on loopback only. It does not sync between computers. Refresh for new data.

## Teach a profile

1. Open Profiles and create an individual such as Bean. Add species or distinguishing notes if known. Profiles can also represent species, activities or environmental interference. Choose one label per second. An individual label does not automatically count toward a species label.
2. Start the receiver in another terminal. For example, python3 mouseradar.py --port /dev/ttyUSB0 --zone enclosure --profile Bean
3. After calibration press 1 for a verified quiet interval, P for the named profile when observed and 0 to stop tagging. Clear each label promptly. Collect multiple sessions. A zone represents a fixed installation. Give each receiver placement its own zone, even when two transmitters have the same firmware MAC.
4. Under Review use the optional camera snapshot or independent observations to confirm, correct, ignore or mark an event unknown. All events lets you revisit decisions. Each review overrides only the trigger second. Older decisions remain in the review log. Ignored and unknown rows do not train the classifier. Only label a mouse after verifying it.
5. In Models choose Train and activate. This fits profiles having at least 30 valid labeled seconds each for the selected zone and sender, including quiet plus at least one other class. Corrections update statistics immediately. Retrain explicitly to include them in a new model. Activate an older version to roll back or pause recognition. The monitor loads the active version each second. --no-model disables guesses. --learn is retained for compatibility.
6. Compare predictions with independent video across several days. Each version stores a separate check that trains on earlier sessions and tests on the latest labeled session when sufficient labels exist. It reports correct, total and unknown windows by class. The deployed version uses all eligible sessions. No recognition accuracy is established by practice.

The lightweight classifier compares six signal features to robust per-profile medians using scaled deviations. It rejects distant or ambiguous matches. The fit score measures relative separation and distance, not probability. Similar animals can overlap, and unfamiliar movement can resemble a known profile. The system cannot establish biological identity or count individuals. Visual confirmation is manual. Neither the camera nor the software supplies a species label automatically for training.

## Reading history

Choose a profile, zone and time range. The dashboard groups valid post-calibration windows by local date and hour. A label can come from a manual key or review. Reviewed triggers are listed separately. Unknown days stay distinct from recorded quiet days. Trigger gap includes time offline. Rate divides labeled triggers by valid recording hours. Short sessions can produce misleading rates. Correct / checked counts reviewed suggestions for this profile, excluding ignored and unknown decisions. The CSV contains daily and hourly summaries. All dates lists recorded days only. Device time and timezone should be correct.

## Map your house

In the live dashboard choose Floor plan, type a unique floor name, then import a top-down PNG or JPEG screenshot or export from the iPhone scan. Repeat per floor. The browser makes a JPEG copy up to 2200 pixels on its longest edge. Keep the original scan separately. Raw 3D meshes, USDZ and point clouds are not imported.

Choose Room or Note, type its text, then click the plan. Choose TX and RX for a recorded sensor, placing each at the corresponding device. Save floor before leaving. Remove targets a marker dot. Manual zones are planning placeholders. Replace them with a recorded pair to see activity. Gold lines indicate one or more motion triggers in the past 24 hours, including unverified ones. The line connects hardware and does not locate a being. Select a sensor below the plan to review events. Practice mode saves its own plans. Use live mode for real plans. Images, labels and snapshots are local, unencrypted files. Keep them private.

## Receiver setup and field guide


### Connect the ESP32 pair

Use two classic Espressif ESP32-DevKitC-32E boards with PCB antennas, two USB-A to Micro-B data cables and a USB charger. The Pi receives data via USB and keeps its own Wi-Fi free. No replacement Pi image is needed.

1. On Windows install the [ESP-IDF 5.5 tools](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32/get-started/windows-setup.html) and open ESP-IDF PowerShell. Use a short writable path without spaces. Connect only the sender. Identify the port in Device Manager and substitute the actual COM ports below.
2. Use the [official paired examples](https://github.com/espressif/esp-csi/tree/master/examples/get-started). These are upstream firmware sources, separate from this application. Use the same checkout for both. Record the revision with git rev-parse HEAD. Firmware builds were not tested here.

       git clone --recursive https://github.com/espressif/esp-csi.git
       Set-Location esp-csi/examples/get-started/csi_send
       idf.py set-target esp32
       idf.py menuconfig
       idf.py -p COM5 flash

3. Label that board TX, unplug it, connect RX and run:

       Set-Location ../csi_recv
       idf.py set-target esp32
       idf.py menuconfig
       idf.py -p COM6 flash

4. Choose matching settings for the two examples, including the sender MAC filter and channel. In the US try 2.4 GHz channel 6 on both. Keep receiver console at 921600 baud and use the CSV output with a quoted bracketed list of signed I/Q integers. Close any serial monitor. Power TX from the charger and connect RX to a Pi USB port.
5. On the Pi install the serial dependency. Use the actual receiver port from the listing.

       sudo apt update
       sudo apt install -y python3-serial
       ls -l /dev/serial/by-id/
       python3 mouseradar.py --port /dev/ttyUSB0 --zone enclosure

   For permission errors check groups. If needed run sudo usermod -aG dialout "$USER" and sign out and back in. On Windows use python -m pip install pyserial and python mouseradar.py --port COM6 --zone enclosure.

## First session

Place the pair outside the enclosure along a natural path, out of chewing reach. Keep the antenna ends clear of metal. Avoid moving the setup, waking or relocating the hamster. Use a quiet interval for 60 valid seconds. C restarts calibration. Record a separate empty-path control away from the enclosure if needed. A quiet occupied enclosure and an empty test area are different conditions.

| Key | Action |
| --- | --- |
| M / S / H | Monitor / variation across radio subcarriers / last five triggers |
| C | Clear the local baseline and current label, keeping saved rows |
| + / - | Raise / lower the threshold multiplier. Higher means fewer alerts |
| L | Show the label key. Press M to return |
| 0 / 1 / 2 | Clear label / quiet background / moving hamster |
| 3 / 4 / 5 | Wheel / human / fan |
| 6 / 7 / 8 / 9 | Visually confirmed mouse / other / resting animal / digging |
| Q | Close log and exit |

Labels persist until changed. Clear with 0 immediately after observed activity. Transition seconds and calibration are excluded from training. Avoid approaching the sensor to label a crossing. Prefer a remote terminal or a stationary observer. Use a new zone name whenever placement changes.

The score is the median across subcarriers of the one-second standard deviation of normalized amplitudes, multiplied by 100. The threshold uses baseline median plus k times a scaled median absolute deviation with a 0.05 floor. An event starts on a crossing and retriggers only after more than four seconds since the last active window. The trace is relative to the limit. The history times are local. A gap is not evidence of quiet.

## Recording and review

    python3 mouseradar.py --port /dev/ttyUSB0 --zone pantry --seconds 28800 --plain
    python3 mouseradar.py --export review.csv

Data lives in ~/MouseRadarData by default. Use --data PATH consistently to override. SQLite stores one row per valid second, including demo/live source, session start, end timestamp, zone, label, score, threshold, event flag, sender and model guess. Export creates a new CSV across all runs. Filter source=live and event=1 for real triggers. Add --raw for short diagnostic runs only. Timestamped gzip files can grow quickly. Check free space before overnight use. Add --bell for an optional terminal beep away from pets.

NO SIGNAL means fewer than ten valid frames per second. Check sender power, cable, matching channel and sender MAC, port, serial permissions and baud. Bad includes boot messages and malformed lines. Drop includes mismatched frame format or sender and queue overload. A three-second gap resets calibration. If the OS changes port names, restart using the stable /dev/serial/by-id/ path.

## Optional Tapo C110 snapshots

Enable a separate local camera account in the Tapo app and find the camera's private IPv4 address. See [TP-Link RTSP setup](https://www.tp-link.com/us/support/faq/2680/). Keep RTSP on a trusted local network. No port forwarding. Aim only at the test area. Glass may reflect infrared illumination.

    sudo apt install -y python3-opencv
    python3 mouseradar.py --port /dev/ttyUSB0 --zone enclosure --camera 192.168.1.50

Replace the example address. Enter the camera account at the prompt, never your TP-Link cloud credentials. Requires OpenCV with FFmpeg RTSP and timeout support. The app uses stream2 and keeps a short in-memory JPEG buffer. It attempts one nearby image per event in snapshots/ named by the CSV stamp rounded to three decimals. Stream delay can obscure fast crossings. Miss counts unavailable or stale images. Use independent continuous recording to check missed detections. Review storage periodically. Nothing is automatically purged.


Run python3 -m unittest -v for all 23 offline checks. Hardware and camera inputs are simulated in tests.
