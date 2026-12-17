use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    process::{Child, ChildStdout, Command, Stdio},
    sync::Mutex,
};
use tauri::{Manager, State, WindowEvent};

struct Engine {
    child: Child,
    replies: BufReader<ChildStdout>,
    active: bool,
}

impl Engine {
    fn start() -> Self {
        let mut child = Command::new("/usr/bin/python")
            .args(["-I", "-u", "-c", include_str!("engine.py")])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .expect("Could not start the Oats recorder");
        let replies = BufReader::new(child.stdout.take().unwrap());
        Self {
            child,
            replies,
            active: false,
        }
    }

    fn send(&mut self, message: Value) -> Result<Value, String> {
        let lost = "Recorder disconnected. Reopen Oats.";
        writeln!(self.child.stdin.as_mut().unwrap(), "{message}").map_err(|_| lost)?;
        let mut line = String::new();
        self.replies.read_line(&mut line).map_err(|_| lost)?;
        let response: Value = serde_json::from_str(&line).map_err(|_| lost)?;
        if let Some(error) = response["error"].as_str() {
            return Err(error.to_owned());
        }
        self.active = response["active"].is_string();
        Ok(response)
    }
}

#[tauri::command]
fn request(engine: State<Mutex<Engine>>, message: Value) -> Result<Value, String> {
    engine.lock().unwrap().send(message)
}

fn activate(app: &tauri::AppHandle, args: Vec<String>) {
    let window = app.get_webview_window("main").unwrap();
    let _ = window.unminimize();
    let _ = window.show();
    let _ = window.set_focus();
    let _ = Command::new("hyprctl")
        .args([
            "dispatch",
            &format!(
                "hl.dsp.focus({{ window = \"pid:{}\" }})",
                std::process::id()
            ),
        ])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    if args.get(1).is_some_and(|s| s == "toggle") {
        let state = app.state::<Mutex<Engine>>();
        if state.lock().unwrap().send(json!({"op":"toggle"})).is_err() {
            let _ = window.eval("alert('Could not toggle recording. Check audio and storage.')");
        }
    }
}

fn main() {
    std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            activate(app, args)
        }))
        .setup(|app| {
            app.manage(Mutex::new(Engine::start()));
            activate(app.handle(), std::env::args().collect());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.state::<Mutex<Engine>>().lock().unwrap().active {
                    api.prevent_close();
                    let _ = window
                        .get_webview_window("main")
                        .unwrap()
                        .eval("alert('Stop recording before closing Oats.')");
                }
            }
        })
        .invoke_handler(tauri::generate_handler![request])
        .run(tauri::generate_context!())
        .expect("Could not open Oats");
}
