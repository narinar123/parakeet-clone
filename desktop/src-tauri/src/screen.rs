use screenshots::Screen;
use std::time::Instant;
use base64::{Engine as _, engine::general_purpose};

pub fn capture_primary_screen() -> Result<String, String> {
    let start = Instant::now();
    
    // Get all screens
    let screens = Screen::all().map_err(|e| format!("Failed to list screens: {:?}", e))?;
    if screens.is_empty() {
        return Err("No screens detected".to_string());
    }

    // Capture the primary screen (index 0 or where is_primary is true)
    let primary_screen = screens.iter()
        .find(|s| s.display_info.is_primary)
        .unwrap_or(&screens[0]);

    let image = primary_screen.capture().map_err(|e| format!("Failed to capture screen: {:?}", e))?;
    let buffer = image.to_png().map_err(|e| format!("Failed to encode image to PNG: {:?}", e))?;
    
    // Convert PNG bytes to base64
    let base64_str = general_purpose::STANDARD.encode(&buffer);
    
    println!("Captured primary screen in {:?}", start.elapsed());
    Ok(base64_str)
}
