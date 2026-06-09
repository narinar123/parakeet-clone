use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tungstenite::{connect, Message};
use url::Url;

pub struct AudioEngine {
    is_running: Arc<AtomicBool>,
}

impl AudioEngine {
    pub fn new() -> Self {
        Self {
            is_running: Arc::new(AtomicBool::new(false)),
        }
    }

    pub fn start_capture(&self, session_id: String, stt_url: String) {
        if self.is_running.load(Ordering::SeqCst) {
            println!("Audio capture is already running.");
            return;
        }

        self.is_running.store(true, Ordering::SeqCst);
        let is_running_clone = self.is_running.clone();

        std::thread::spawn(move || {
            println!("Starting audio capture thread...");
            
            // Connect to STT service
            let url_str = format!("{}/{}", stt_url, session_id);
            let url = match Url::parse(&url_str) {
                Ok(u) => u,
                Err(e) => {
                    eprintln!("Failed to parse STT URL: {:?}", e);
                    is_running_clone.store(false, Ordering::SeqCst);
                    return;
                }
            };

            println!("Connecting audio capture to STT worker at: {}", url);
            let (mut socket, _) = match connect(url) {
                Ok(conn) => conn,
                Err(e) => {
                    eprintln!("Failed to connect to STT worker: {:?}", e);
                    is_running_clone.store(false, Ordering::SeqCst);
                    return;
                }
            };

            // Set up CPAL audio input
            let host = cpal::default_host();
            
            // Try to find loopback/system audio input. Default to input microphone as fallback.
            let device = match host.default_input_device() {
                Some(d) => d,
                None => {
                    eprintln!("No audio input device found.");
                    is_running_clone.store(false, Ordering::SeqCst);
                    return;
                }
            };

            println!("Capturing audio from device: {:?}", device.name().unwrap_or_default());

            // 16kHz mono 16-bit PCM config
            let config = cpal::StreamConfig {
                channels: 1,
                sample_rate: cpal::SampleRate(16000),
                buffer_size: cpal::BufferSize::Default,
            };

            let err_fn = |err| eprintln!("an error occurred on stream: {}", err);

            // Mutex or channel to bridge callback thread to websocket writer thread
            let (tx, rx) = std::sync::mpsc::channel::<Vec<i16>>();

            let stream = match device.build_input_stream(
                &config,
                move |data: &[i16], _: &cpal::InputCallbackInfo| {
                    // Send captured PCM samples to the main channel
                    let _ = tx.send(data.to_vec());
                },
                err_fn,
                None
            ) {
                Ok(s) => s,
                Err(e) => {
                    eprintln!("Failed to build CPAL input stream: {:?}", e);
                    is_running_clone.store(false, Ordering::SeqCst);
                    return;
                }
            };

            if let Err(e) = stream.play() {
                eprintln!("Failed to start playing stream: {:?}", e);
                is_running_clone.store(false, Ordering::SeqCst);
                return;
            }

            println!("Audio stream is active.");

            // Web socket writing loop
            while is_running_clone.load(Ordering::SeqCst) {
                if let Ok(samples) = rx.recv_timeout(std::time::Duration::from_millis(100)) {
                    // Convert samples to raw bytes (little-endian bytes for int16)
                    let mut byte_buffer = Vec::with_capacity(samples.len() * 2);
                    for sample in samples {
                        byte_buffer.extend_from_slice(&sample.to_le_bytes());
                    }
                    
                    if let Err(e) = socket.write_message(Message::Binary(byte_buffer)) {
                        eprintln!("Error sending audio byte chunk: {:?}", e);
                        break;
                    }
                }
            }

            println!("Stopping audio stream...");
            let _ = stream.pause();
            is_running_clone.store(false, Ordering::SeqCst);
        });
    }

    pub fn stop_capture(&self) {
        self.is_running.store(false, Ordering::SeqCst);
        println!("Audio capture requested to stop.");
    }

    pub fn is_active(&self) -> bool {
        self.is_running.load(Ordering::SeqCst)
    }
}
