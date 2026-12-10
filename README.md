# FACIEE-Hackathon-2026
Solutia echipei Raspberry_Not_Found pentru hackathon-ul organizat de FACIEE cu o tema smart home

UI demo (inspiration, not final implementation): see [Interfata/README.md](Interfata/README.md) for running the
shared Flask dashboard, the Dillo view, Arduino integration and AI result hooks.

On the Pi, the demo is at `~/Hackathon/2026/scripts/demo/` and shared models
remain at `~/Hackathon/2026/models/`. This demo is not a persistent service.

Live gesture/fall/people observations: [ai/README.md](ai/README.md) explains
`--vision`, the existing model assets and target verification limits.

Wireless acquisition through the existing IoT service: run
`~/.local/bin/python3.12 main.py --iot-device esp8266-01` from the demo root,
adding `--vision` if wanted. The new sensor sketch, matching-key preservation,
manual API and target validation limits are documented in
[Arduino to Rasp/PROTOCOL.md](Arduino%20to%20Rasp/PROTOCOL.md).
