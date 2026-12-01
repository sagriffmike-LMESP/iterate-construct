// Field Review for Windows: the shared web app in a WebView2 window, plus the bundled generator engine
// (frgen.exe sidecar) which the Builder starts on demand and which exits when this app closes.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_http::init())
        .run(tauri::generate_context!())
        .expect("error while running Field Review");
}
