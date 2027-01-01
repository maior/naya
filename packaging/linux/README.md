# The Linux app

A window, notices and buttons around `naya home`. What is seen in the window, and in which words, is decided by `naya home`; this folder draws nothing of it.

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0    # Ubuntu; many desktops have the first two
python3 packaging/linux/make.py DIR --menu                      # DIR/Naya, start naya-app there or in the menu of your programs
python -m pytest packaging/linux                                # starts it and presses its buttons; needs xvfb too
```

- Nothing is built: it is Python for the GTK 4 and the WebKitGTK 6 of the system, and it runs with the Python of the system. Without `--menu` nothing is written outside `DIR/Naya`.
- It uses the Naya and the Rust of this computer, as a terminal finds them. `~/.config/naya-app/settings.json` can name others: `naya` is the path of the command, `env` goes before what the shell sets.
- What the app starts ends with the app, also when it is killed. When it is quit, the servers first give the answers that they are making. A server that a terminal started is shown and left alone.
- When a page of the window breaks, it is loaded again, and what was on it is not written to the disk. For Naya and your servers the setting of the computer stays.
- Closing the window hides it, and the watching goes on. There is no sign beside the clock, for GNOME has no place for one: the desktop shows a notice when something needs you, and a press on it brings the window back. So does starting Naya once more. Quit is in the menu of the window.
- Only the buttons of the app start and end a server. The pages in the window get nothing from the app and reach no other computer, whatever is on them.
- `naya_app/driver.py` is only in the app of the tests (`--test`).

## Ubuntu 24.04

WebKit locks every page in with `bwrap`, and Ubuntu 24.04 forbids `bwrap` to do so (Ubuntu 26.04 allows it). The app then works without the picture in the window: buttons and notices stay, and the window gives the address for a browser. Who looks after the computer can allow it, for `bwrap` alone; every program may then use `bwrap`:

```bash
sudo tee /etc/apparmor.d/bwrap <<'EOF'
abi <abi/4.0>,
include <tunables/global>
profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
}
EOF
sudo apparmor_parser -r /etc/apparmor.d/bwrap
```

The app never switches that lock off by itself.
