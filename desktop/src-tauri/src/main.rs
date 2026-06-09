// Prevents additional console window on Windows in release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod audio;
mod screen;

use audio::AudioEngine;
use std::sync::Mutex;
use tauri::{State, Manager, GlobalShortcutManager};

struct AppState {
    audio_engine: Mutex<AudioEngine>,
}

#[tauri::command]
fn start_audio_capture(session_id: String, state: State<'_, AppState>) -> Result<String, String> {
    let engine = state.audio_engine.lock().map_err(|_| "Failed to lock audio engine".to_string())?;
    // Local STT service URL
    let stt_url = "ws://localhost:8001/ws/stt".to_string();
    engine.start_capture(session_id, stt_url);
    Ok("Audio capture started".to_string())
}

#[tauri::command]
fn stop_audio_capture(state: State<'_, AppState>) -> Result<String, String> {
    let engine = state.audio_engine.lock().map_err(|_| "Failed to lock audio engine".to_string())?;
    engine.stop_capture();
    Ok("Audio capture stopped".to_string())
}

#[tauri::command]
fn is_audio_active(state: State<'_, AppState>) -> Result<bool, String> {
    let engine = state.audio_engine.lock().map_err(|_| "Failed to lock audio engine".to_string())?;
    Ok(engine.is_active())
}

#[tauri::command]
fn capture_screen() -> Result<String, String> {
    screen::capture_primary_screen()
}

fn main() {
    tauri::Builder::default()
        .manage(AppState {
            audio_engine: Mutex::new(AudioEngine::new()),
        })
        .invoke_handler(tauri::generate_handler![
            start_audio_capture,
            stop_audio_capture,
            is_audio_active,
            capture_screen
        ])
        .setup(|app| {
            // Register a global shortcut to capture screen and trigger copilot
            let app_handle = app.handle();
            let mut shortcut_manager = app.global_shortcut_manager();
            
            // Register Command+Shift+S (macOS) or Alt+Shift+S (Windows) as overlay OCR triggers
            let shortcut = if cfg!(target_os = "macos") {
                "Cmd+Shift+S"
            } else {
                "Alt+Shift+S"
            };

            let _ = shortcut_manager.register(shortcut, move || {
                println!("Global shortcut triggered: capturing screen...");
                if let Some(main_window) = app_handle.get_window("main") {
                    // Emit event to the frontend React app to run the OCR screenshot pipeline
                    let _ = main_window.emit("trigger-shortcut-ocr", ());
                }
            });

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
