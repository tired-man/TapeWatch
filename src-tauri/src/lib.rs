use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Manager, WindowEvent,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

#[tauri::command]
fn set_overlay_click_through(app: AppHandle, enabled: bool) -> Result<(), String> {
    if let Some(win) = app.get_webview_window("overlay") {
        win.set_ignore_cursor_events(enabled).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn toggle_boss_mode(app: &AppHandle) {
    let main_vis = app
        .get_webview_window("main")
        .and_then(|w| w.is_visible().ok())
        .unwrap_or(false);
    let overlay_vis = app
        .get_webview_window("overlay")
        .and_then(|w| w.is_visible().ok())
        .unwrap_or(false);

    if main_vis || overlay_vis {
        if let Some(w) = app.get_webview_window("main") {
            let _ = w.hide();
        }
        if let Some(w) = app.get_webview_window("overlay") {
            let _ = w.hide();
        }
    } else if let Some(w) = app.get_webview_window("overlay") {
        let _ = w.show();
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .invoke_handler(tauri::generate_handler![set_overlay_click_through])
        .setup(|app| {
            // System Tray Menu
            let show_main = MenuItem::with_id(app, "show_main", "显示/隐藏主看板", true, None::<&str>)?;
            let show_overlay = MenuItem::with_id(app, "show_overlay", "显示/隐藏极简悬浮窗", true, None::<&str>)?;
            let disable_ct = MenuItem::with_id(app, "disable_ct", "解除悬浮窗鼠标穿透", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "退出 TapeWatch", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_main, &show_overlay, &disable_ct, &quit])?;

            TrayIconBuilder::new()
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show_main" => {
                        if let Some(w) = app.get_webview_window("main") {
                            if w.is_visible().unwrap_or(false) {
                                let _ = w.hide();
                            } else {
                                let _ = w.show();
                                let _ = w.set_focus();
                            }
                        }
                    }
                    "show_overlay" => {
                        if let Some(w) = app.get_webview_window("overlay") {
                            if w.is_visible().unwrap_or(false) {
                                let _ = w.hide();
                            } else {
                                let _ = w.show();
                            }
                        }
                    }
                    "disable_ct" => {
                        if let Some(w) = app.get_webview_window("overlay") {
                            let _ = w.set_ignore_cursor_events(false);
                        }
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .build(app)?;

            // Global Boss Key: Alt+Space
            let boss_shortcut = Shortcut::new(Some(Modifiers::ALT), Code::Space);
            let handle = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(boss_shortcut, move |_app, _sc, ev| {
                if ev.state() == ShortcutState::Pressed {
                    toggle_boss_mode(&handle);
                }
            });

            // Minimize main window to tray instead of exiting
            if let Some(main_win) = app.get_webview_window("main") {
                let win_clone = main_win.clone();
                main_win.on_window_event(move |event| {
                    if let WindowEvent::CloseRequested { api, .. } = event {
                        api.prevent_close();
                        let _ = win_clone.hide();
                    }
                });
            }

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running TapeWatch desktop application");
}
