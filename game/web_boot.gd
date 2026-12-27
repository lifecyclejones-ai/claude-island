extends Control
# The first thing in a browser. With play.py the window of the downloaded game (patcher.gd) comes first, for signing in.
const Wrapper := preload("res://classic/online/wrapper.gd")
const GAME := "res://classic/company.tscn"

func _ready() -> void:
	if Wrapper.on:
		set_anchors_and_offsets_preset(PRESET_FULL_RECT)
		RenderingServer.set_default_clear_color(Color("16181c"))
		var window = load("res://classic/patcher.gd").new()
		window.setup(Wrapper.here)
		add_child(window)
		window.board.get_node("Close").hide() # there it is the tab that is closed
		window.there = true
		window.part = 1.
		await window.play
		await get_tree().process_frame # the button is still busy
		window.free()
		get_window().content_scale_size = Vector2i(1100,680)
	get_tree().change_scene_to_file.call_deferred(GAME)

func _begin() -> void: pass # tells patcher.gd to leave the window as it is
