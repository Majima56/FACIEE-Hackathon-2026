HEARTH-BERRY - THE ARDUINO MEGA PROGRAM
=======================================

This bundle compiles and uploads to the Arduino Mega the program that reads the
sensors and drives the doors and lights. A single script does everything from
this folder. You do not need to install the Arduino IDE.

{credentials}WARNING: THIS BUNDLE CONTAINS THE CONNECTION KEYS (SmartHome/Secrets.h)
{credentials}-------------------------------------------------------------------
{credentials}Secrets.h holds the IoT Wi-Fi password and the board's key. Anyone who has it can
{credentials}join the IoT network and pretend to be your board (fake sensor data).
{credentials} - Do not send the bundle by e-mail, chat or USB stick, and do not put it in the cloud.
{credentials} - After uploading, delete the folder AND the downloaded archive, then empty the Trash.
{credentials} - If the bundle reached someone else, ask the administrator to change the keys.
{credentials}
{nocredentials}WARNING: THIS BUNDLE DOES NOT CONTAIN THE CONNECTION KEYS
{nocredentials}---------------------------------------------------------
{nocredentials}Before starting, copy your existing Secrets.h (from the already paired board)
{nocredentials}into the SmartHome folder, next to SmartHome.ino. Without it compiling stops.
{nocredentials}Alternatively, download the bundle with credentials from the System page.
{nocredentials}

WHAT YOU NEED
-------------
 - a computer with {os_name} and an internet connection (only the first run downloads
   a few hundred MB: arduino-cli, the Mega support and the libraries);
 - about 600 MB of free disk space;
 - the Arduino Mega 2560 board and a USB DATA cable (some cables only charge);
 - about 10 minutes the first time, 1-2 minutes afterwards.

STEPS
-----
1. Extract the bundle.
{windows}   Right-click the .zip file -> "Extract All..." -> "Extract".
{windows}   Do not start the script from inside the archive.
{macos}   Double-click the .zip file; a folder appears next to it.
{linux}   Right-click the .zip file -> "Extract here" (or: unzip archive-name.zip).

2. Connect the Arduino Mega to the computer with the USB cable. If doors or lamps
   are wired to the board, make sure nobody is next to them: the board restarts.

3. Start the script:
{windows}   Double-click "Install-Arduino.bat".
{windows}   If "Windows protected your PC" appears: "More info" -> "Run anyway".
{macos}   RIGHT-click (or Control-click) "Install-Arduino.command" -> "Open" -> "Open".
{macos}   (A plain double-click may be refused for a file downloaded from the internet.)
{macos}   If it still fails: open Terminal, type "bash " (with a space), drag the file
{macos}   install.sh from the tools folder into the Terminal window and press Enter.
{linux}   Open a terminal in this folder (right-click -> "Open in Terminal") and type:
{linux}      bash Install-Arduino.sh
{linux}   then press Enter.

4. Follow the messages in the window:
   - steps 1-4 run on their own (download, installation, compiling);
   - step 5 shows the list of ports. A genuine board shows as "Arduino Mega or
     Mega 2560" and its number is suggested in square brackets: press Enter.
     A clone may show as "unknown"; if there is only one port in the list, that is it.
     If unsure, unplug the board, run again and see which port disappears;
   - confirm with "y" and Enter.

5. When "Done!" appears, go back to Hearth-Berry, System page. New sensor data
   should appear within seconds; the application checks the board by itself. Only
   then configure doors and lights in "Doors and lights".
{credentials}
{credentials}6. Delete the folder and the downloaded archive (see WARNING above).

TROUBLESHOOTING
---------------
"No serial port found"
   - try another USB cable (many cables only charge) and another USB port;
{windows}   - for clone boards (CH340 chip) Windows usually installs the driver through
{windows}     Windows Update; wait a minute after connecting. Otherwise look for the
{windows}     "CH340 driver" on the board maker's website.
{macos}   - for clone boards (CH340 chip) recent macOS versions include the driver;
{macos}     older versions may need the driver from the board maker.
{linux}   - check with "ls /dev/ttyACM* /dev/ttyUSB*" whether a new port appears.

"Uploading failed" or "not in sync" / "timeout" messages
   - close the Arduino IDE and any open Serial Monitor, then run again;
   - check that you chose the right port;
   - press the board's RESET button once right before step 6.
{linux}
{linux}"Your account may not use the board's USB port yet"
{linux}   This is fixed once. The script shows the exact commands for your computer; the
{linux}   group is usually "dialout" (Ubuntu, Debian, Mint) or "uucp" (Arch, Manjaro,
{linux}   CachyOS). Below, replace GROUP with the name shown.
{linux}   1. Copy the command "sudo usermod -aG GROUP your-name" shown, paste it into the
{linux}      terminal (Ctrl+Shift+V) and press Enter. Type your account password and press
{linux}      Enter; nothing appears on screen while you type it, that is normal.
{linux}   2. Quick way, no sign-out: in the same terminal type
{linux}         newgrp GROUP
{linux}      press Enter, then type
{linux}         bash Install-Arduino.sh
{linux}      and press Enter. The installation starts again, now with access to the port.
{linux}   3. If the message still appears: save your work, close your programs and sign out
{linux}      from the system menu (usually top-right corner or the start menu: "Log out",
{linux}      "Sign out" or "End session"). On the login screen sign in again with your
{linux}      password. If you cannot find it, restart the computer. Then open the terminal
{linux}      in the bundle folder again and run "bash Install-Arduino.sh".
{linux}   Check: the "groups" command lists your account groups; GROUP must be there.

"The downloaded file does not match the official checksum"
   - do not bypass this check. The download may be corrupt or a network may be
     altering files. Try later or from another network.

No data in Hearth-Berry after uploading
   - check the power of the board and of the Wi-Fi module;
   - check on the System page that the IoT link is active;
   - the keys in Secrets.h must be those of the board paired with the Pi.

WHAT THE SCRIPT DOES (FOR THE CURIOUS)
--------------------------------------
 - downloads arduino-cli @@CLI_VERSION@@ from downloads.arduino.cc and checks its
   SHA-256 fingerprint against the value written in the script;
 - installs into the ".arduino" folder here the "arduino:avr" @@AVR_CORE@@ support and
   the libraries @@LIBRARY_LIST@@. Nothing is installed system-wide and an existing
   Arduino IDE is not changed. To uninstall, delete the folder;
 - compiles the SmartHome folder for "arduino:avr:mega" and uploads it to the chosen port.
 - options for advanced users:
{windows}     tools\install.ps1 -CompileOnly | -Port COM5 | -Yes
{linux}     bash tools/install.sh --compile-only | --port /dev/ttyACM0 | --yes
{macos}     bash tools/install.sh --compile-only | --port /dev/cu.usbmodem1101 | --yes

manifest.json lists the SHA-256 fingerprints of the sources in the bundle (for
checking, not a digital signature). The program is not verified on every build;
check the wiring and voltages before connecting doors or lamps.
