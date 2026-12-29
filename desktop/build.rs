fn main() {
    // The page may only call these functions of the program (see capabilities/bubble.json)
    let commands = tauri_build::AppManifest::new().commands(&["fit", "drag", "open_page", "menu"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(commands)).expect("tauri build");
}
