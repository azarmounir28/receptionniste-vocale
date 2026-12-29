//! Accueil vocal: a small bubble that stays above the other windows, like Siri.
//!
//! Rust does what a web page cannot do: the floating window, the keyboard shortcut that works everywhere,
//! the icon next to the clock, and starting the Python server and n8n without any black window.
//! The conversation itself is the page http://localhost:8600/bubble, served by server.py.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod services;

use std::{thread, time::Duration};

use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::TrayIconBuilder,
    AppHandle, LogicalSize, Manager, PhysicalPosition, WebviewWindow, Wry,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

const SERVER: &str = "http://localhost:8600";
const MARGIN: i32 = 18;

fn bubble(app: &AppHandle) -> WebviewWindow {
    app.get_webview_window("bubble").expect("the bubble window is created at start-up")
}

/// Changes the size of the window. The bottom right corner does not move, so the bubble grows upwards.
#[tauri::command]
fn fit(window: WebviewWindow, width: f64, height: f64) -> tauri::Result<()> {
    let (place, old) = (window.outer_position()?, window.outer_size()?);
    let new = LogicalSize::new(width.clamp(80.0, 600.0), height.clamp(80.0, 900.0)).to_physical::<u32>(window.scale_factor()?);
    let mut x = place.x + old.width as i32 - new.width as i32;
    let mut y = place.y + old.height as i32 - new.height as i32;
    if let Some(screen) = window.current_monitor()? {
        let area = screen.work_area();
        x = x.clamp(area.position.x, (area.position.x + area.size.width as i32 - new.width as i32).max(area.position.x));
        y = y.clamp(area.position.y, (area.position.y + area.size.height as i32 - new.height as i32).max(area.position.y));
    }
    window.set_size(new)?;
    window.set_position(PhysicalPosition::new(x, y))
}

#[tauri::command]
fn drag(window: WebviewWindow) -> tauri::Result<()> {
    window.start_dragging()
}

/// Opens one of the project's own pages in the normal browser.
#[tauri::command]
fn open_page(name: String) {
    if ["garage", "avocats", "conciergerie", "coulisses", "taches", "iphone"].contains(&name.as_str()) {
        let _ = open::that_detached(format!("{SERVER}/{name}"));
    }
}

/// The same menu for a right click on the bubble and for the icon next to the clock.
struct SharedMenu(Menu<Wry>);

#[tauri::command]
fn menu(window: WebviewWindow) -> tauri::Result<()> {
    window.popup_menu(&window.state::<SharedMenu>().0)
}

fn show(app: &AppHandle, script: &str) {
    let window = bubble(app);
    let _ = window.show();
    let _ = window.set_focus();
    let _ = window.eval(script);
}

fn corner(window: &WebviewWindow) -> tauri::Result<()> {
    if let Some(screen) = window.primary_monitor()? {
        let (area, size) = (screen.work_area(), window.outer_size()?);
        window.set_position(PhysicalPosition::new(
            area.position.x + area.size.width as i32 - size.width as i32 - MARGIN,
            area.position.y + area.size.height as i32 - size.height as i32 - MARGIN,
        ))?;
    }
    Ok(())
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let item = |id: &str, text: &str| MenuItem::with_id(app, id, text, true, None::<&str>);
    let businesses = Submenu::with_items(app, "Entreprise", true, &[
        &item("b:garage", "Garage Tournevent")?, &item("b:avocats", "Cabinet Merisier && Daunou")?, &item("b:conciergerie", "Mouja Stays")?])?;
    let pages = Submenu::with_items(app, "Ouvrir dans le navigateur", true, &[
        &item("p:garage", "Page du client")?, &item("p:coulisses", "Coulisses")?, &item("p:taches", "Tâches du projet")?])?;
    let menu = Menu::with_items(app, &[
        &item("talk", "Parler (Ctrl+Alt+J)")?, &businesses, &item("p:iphone", "Relier mon iPhone")?, &pages, &PredefinedMenuItem::separator(app)?,
        &item("hide", "Masquer la bulle")?, &item("quit", "Quitter")?])?;
    TrayIconBuilder::new()
        .icon(app.default_window_icon().cloned().expect("icon"))
        .tooltip("Accueil vocal")
        .menu(&menu)
        .build(app)?;
    app.manage(SharedMenu(menu));
    app.on_menu_event(|app, event| match event.id().as_ref() {
            "talk" => show(app, "window.talk && talk()"),
            "hide" => { let _ = bubble(app).hide(); }
            "quit" => app.exit(0),
            id => match id.split_once(':') {
                Some(("b", name)) => show(app, &format!("window.choose && choose('{name}')")),
                Some(("p", name)) => open_page(name.to_string()),
                _ => {}
            },
        });
    Ok(())
}

/// The microphone is allowed for the page of the local server, and for nothing else.
#[cfg(windows)]
fn allow_microphone(window: &WebviewWindow) -> tauri::Result<()> {
    use webview2_com::{take_pwstr, Microsoft::Web::WebView2::Win32::*, PermissionRequestedEventHandler};
    window.with_webview(|view| unsafe {
        let Ok(core) = view.controller().CoreWebView2() else { return };
        let handler = PermissionRequestedEventHandler::create(Box::new(|_, args| {
            let Some(args) = args else { return Ok(()) };
            let (mut kind, mut uri) = (COREWEBVIEW2_PERMISSION_KIND::default(), Default::default());
            args.PermissionKind(&mut kind)?;
            args.Uri(&mut uri)?;
            if kind == COREWEBVIEW2_PERMISSION_KIND_MICROPHONE && take_pwstr(uri).starts_with(SERVER) {
                args.SetState(COREWEBVIEW2_PERMISSION_STATE_ALLOW)?;
            }
            Ok(())
        }));
        let mut token = Default::default();
        let _ = core.add_PermissionRequested(&handler, &mut token);
    })
}
#[cfg(not(windows))]
fn allow_microphone(_: &WebviewWindow) -> tauri::Result<()> { Ok(()) }

fn main() {
    let shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyJ);
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app, "")))
        .plugin(tauri_plugin_global_shortcut::Builder::new()
            .with_handler(|app, _, event| {
                if event.state() == ShortcutState::Pressed { show(app, "window.talk && talk()"); }
            })
            .build())
        .invoke_handler(tauri::generate_handler![fit, drag, open_page, menu])
        .setup(move |app| {
            let handle = app.handle().clone();
            tray(&handle)?;
            // Another program may already use this shortcut: the bubble and the tray still work
            let _ = app.global_shortcut().register(shortcut);
            let window = bubble(&handle);
            allow_microphone(&window)?;
            corner(&window)?;
            window.show()?;
            thread::spawn(move || {
                let trouble = services::start_all();
                for _ in 0..240 {
                    if services::answers(services::SERVER_PORT) {
                        let _ = bubble(&handle).navigate(format!("{SERVER}/bubble").parse().expect("valid address"));
                        return;
                    }
                    thread::sleep(Duration::from_millis(500));
                }
                let text = trouble.unwrap_or_else(|| "Le serveur ne répond pas. Lancez LANCER.bat pour lire l'erreur.".into());
                let _ = bubble(&handle).eval(format!("trouble({text:?})"));
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("the bubble could not start");
}
