extends RefCounted
# play.py, the small program that hands this page out for online play. It says so in window.SKELETRIX. A browser can neither send
# X-Key nor open a door for the sign-in to come back to, so that program does both. Without it none of this is used.
static var on: bool = OS.has_feature("web") and JavaScriptBridge.eval("window.SKELETRIX ? 1 : 0",true) == 1
static var here: String = str(JavaScriptBridge.eval("location.origin",true)) if on else "" # all the server is asked goes through there
static var home: String = str(JavaScriptBridge.eval("window.SKELETRIX.home",true)) if on else ""
static var port: int = here.get_slice(":",2).to_int()
const MARK := ["X-Wrapper: 1"] # no other page may send this
