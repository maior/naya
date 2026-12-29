import Cocoa

signal(SIGPIPE, SIG_IGN)
let app = NSApplication.shared, delegate = App()
#if TESTING
app.setActivationPolicy(.accessory)
#else
app.setActivationPolicy(.regular)
#endif
app.delegate = delegate
app.run()
