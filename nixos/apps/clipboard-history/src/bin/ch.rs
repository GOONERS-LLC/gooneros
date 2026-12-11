use std::fs;
use std::path::PathBuf;
use std::time::{SystemTime, UNIX_EPOCH};

use aes_gcm::aead::Aead;
use aes_gcm::{Aes256Gcm, KeyInit, Nonce};
use rand::RngCore;
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone)]
struct StoredImage {
    png: Vec<u8>,
    w: u32,
    h: u32,
}

#[derive(Serialize, Deserialize, Clone)]
struct Item {
    id: u64,
    text: Option<String>,
    image: Option<StoredImage>,
    hash: Option<u64>,
    pinned: bool,
    time: u64,
    copies: u64,
    #[serde(default)]
    app: Option<String>,
    #[serde(default)]
    burn: bool,
    #[serde(default)]
    tags: Vec<String>,
    #[serde(default)]
    note: Option<String>,
    #[serde(default)]
    html: Option<String>,
    #[serde(default)]
    files: Vec<String>,
}

fn data_file() -> PathBuf {
    dirs::data_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("clipboard_history.json")
}

fn crypto_key() -> Option<[u8; 32]> {
    let entry = keyring::Entry::new("clipboard-history", "history").ok()?;
    match entry.get_password() {
        Ok(p) => match hex::decode(&p) {
            Ok(b) if b.len() == 32 => {
                let mut k = [0u8; 32];
                k.copy_from_slice(&b);
                Some(k)
            }
            _ => None,
        },
        Err(keyring::Error::NoEntry) => {
            let mut key = [0u8; 32];
            rand::thread_rng().fill_bytes(&mut key);
            let hexkey = hex::encode(key);
            entry.set_password(&hexkey).ok()?;
            Some(key)
        }
        Err(_) => None,
    }
}

fn decrypt_bytes(data: &[u8], key: &[u8; 32]) -> Option<Vec<u8>> {
    if data.len() < 12 {
        return None;
    }
    let cipher = Aes256Gcm::new_from_slice(key).expect("invalid key length");
    cipher
        .decrypt(Nonce::from_slice(&data[..12]), &data[12..])
        .ok()
}

fn encrypt_bytes(bytes: &[u8], key: &[u8; 32]) -> Vec<u8> {
    let cipher = Aes256Gcm::new_from_slice(key).expect("invalid key length");
    let mut nonce = [0u8; 12];
    rand::thread_rng().fill_bytes(&mut nonce);
    let ct = cipher
        .encrypt(Nonce::from_slice(&nonce), bytes)
        .expect("encryption failed");
    let mut out = Vec::with_capacity(12 + ct.len());
    out.extend_from_slice(&nonce);
    out.extend_from_slice(&ct);
    out
}

fn load_items(path: &PathBuf) -> Vec<Item> {
    let raw = match fs::read(path) {
        Ok(r) => r,
        Err(_) => return Vec::new(),
    };
    let plain = if raw.starts_with(b"chp1enc:") {
        crypto_key()
            .and_then(|k| decrypt_bytes(&raw[8..], &k))
            .unwrap_or_default()
    } else if raw.starts_with(b"chp1:") {
        raw[5..].to_vec()
    } else {
        raw
    };
    serde_json::from_slice(&plain).unwrap_or_default()
}

fn save_items(path: &PathBuf, items: &[Item], encrypt: bool) {
    let json = serde_json::to_vec(items).unwrap_or_default();
    let out = if encrypt {
        match crypto_key() {
            Some(k) => {
                let mut v = b"chp1enc:".to_vec();
                v.extend(encrypt_bytes(&json, &k));
                v
            }
            None => json,
        }
    } else {
        json
    };
    if let Some(dir) = path.parent() {
        let _ = fs::create_dir_all(dir);
    }
    let _ = fs::write(path, out);
}

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn preview(item: &Item) -> String {
    if let Some(text) = &item.text {
        let one_line: String = text.replace('\n', " ");
        let clipped: String = one_line.chars().take(100).collect();
        if one_line.chars().count() > 100 {
            format!("{}...", clipped)
        } else {
            clipped
        }
    } else if let Some(img) = &item.image {
        format!("[IMG] {}x{} ({} KB)", img.w, img.h, img.png.len() / 1024)
    } else {
        String::new()
    }
}

fn fmt_time(t: u64) -> String {
    if t == 0 {
        return String::new();
    }
    let d = now().saturating_sub(t);
    if d < 60 {
        "now".into()
    } else if d < 3600 {
        format!("{}m", d / 60)
    } else if d < 86400 {
        format!("{}h", d / 3600)
    } else {
        format!("{}d", d / 86400)
    }
}

fn usage() {
    println!("Clipboard History CLI (ch)");
    println!();
    println!("USAGE:");
    println!("  ch add <text>                 Add text to history");
    println!("  ch list [N]                   List N most recent items (default 20)");
    println!("  ch search <query>             Search history");
    println!("  ch copy <index>               Copy item to clipboard");
    println!("  ch delete <index>             Delete item");
    println!("  ch pin <index> [on|off]       Pin or unpin item");
    println!("  ch note <index> <text>        Set or clear an item note");
    println!("  ch clear [--keep-pinned]      Clear history");
    println!("  ch stats                      Show history statistics");
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        usage();
        std::process::exit(1);
    }
    let cmd = args[0].as_str();
    let path = data_file();
    match cmd {
        "add" => {
            let text = args[1..].join(" ");
            if text.trim().is_empty() {
                eprintln!("error: nothing to add");
                std::process::exit(1);
            }
            let mut items = load_items(&path);
            let next = items.iter().map(|i| i.id).max().unwrap_or(0) + 1;
            if let Some(pos) = items.iter().position(|i| i.text.as_deref() == Some(&text)) {
                if !items[pos].pinned {
                    items.remove(pos);
                } else {
                    let item = items.remove(pos);
                    items.insert(0, item);
                    save_items(&path, &items, true);
                    println!("added (moved to top)");
                    return;
                }
            }
            items.insert(
                0,
                Item {
                    id: next,
                    text: Some(text.clone()),
                    image: None,
                    hash: None,
                    pinned: false,
                    time: now(),
                    copies: 0,
                    app: None,
                    burn: false,
                    tags: Vec::new(),
                    note: None,
                    html: None,
                    files: Vec::new(),
                },
            );
            items.truncate(10_000);
            save_items(&path, &items, true);
            println!("added: {}", preview(&items[0]));
        }
        "list" => {
            let n = args
                .get(1)
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(20);
            let items = load_items(&path);
            if items.is_empty() {
                println!("history is empty");
                return;
            }
            for (i, it) in items.iter().take(n).enumerate() {
                let pin = if it.pinned { "[PIN] " } else { "" };
                let copies = if it.copies > 0 {
                    format!(" · {}x copied", it.copies)
                } else {
                    String::new()
                };
                println!("{:>4}  {}{:<5}{}{}", i, pin, fmt_time(it.time), preview(it), copies);
            }
        }
        "search" => {
            let q = args[1..].join(" ").to_lowercase();
            let items = load_items(&path);
            let mut found = 0;
            for (i, it) in items.iter().enumerate() {
                let text = it.text.as_deref().unwrap_or("[image]").to_lowercase();
                if q.split_whitespace().all(|w| text.contains(w)) {
                    let pin = if it.pinned { "[PIN] " } else { "" };
                    println!("{:>4}  {}{:<5}{}", i, pin, fmt_time(it.time), preview(it));
                    found += 1;
                    if found >= 50 {
                        break;
                    }
                }
            }
            if found == 0 {
                println!("no matches");
            }
        }
        "copy" => {
            let idx: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(usize::MAX);
            let items = load_items(&path);
            let Some(item) = items.get(idx) else {
                eprintln!("error: no item at index {}", idx);
                std::process::exit(1);
            };
            let ok = if let Some(text) = &item.text {
                arboard::Clipboard::new()
                    .and_then(|mut c| c.set_text(text.clone()))
                    .is_ok()
            } else if let Some(img) = &item.image {
                image::load_from_memory(&img.png)
                    .map(|im| im.to_rgba8())
                    .map(|rgba| {
                        arboard::Clipboard::new()
                            .and_then(|mut c| {
                                c.set_image(arboard::ImageData {
                                    width: rgba.width() as usize,
                                    height: rgba.height() as usize,
                                    bytes: std::borrow::Cow::Owned(rgba.into_raw()),
                                })
                            })
                            .is_ok()
                    })
                    .unwrap_or(false)
            } else {
                false
            };
            if ok {
                let mut items = load_items(&path);
                if let Some(found) = items.iter_mut().find(|i| i.id == item.id) {
                    found.copies += 1;
                }
                save_items(&path, &items, true);
                println!("copied to clipboard");
            } else {
                eprintln!("error: could not copy to clipboard");
                std::process::exit(1);
            }
        }
        "delete" => {
            let idx: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(usize::MAX);
            let mut items = load_items(&path);
            if idx >= items.len() {
                eprintln!("error: no item at index {}", idx);
                std::process::exit(1);
            }
            items.remove(idx);
            save_items(&path, &items, true);
            println!("deleted");
        }
        "pin" => {
            let idx: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(usize::MAX);
            let want = match args.get(2).map(|s| s.as_str()) {
                Some("on") => Some(true),
                Some("off") => Some(false),
                _ => None,
            };
            let mut items = load_items(&path);
            let Some(item) = items.get_mut(idx) else {
                eprintln!("error: no item at index {}", idx);
                std::process::exit(1);
            };
            item.pinned = want.unwrap_or(!item.pinned);
            println!(
                "item {} {}",
                idx,
                if item.pinned { "pinned" } else { "unpinned" }
            );
            save_items(&path, &items, true);
        }
        "note" => {
            let idx: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(usize::MAX);
            let text = args[2..].join(" ").trim().to_string();
            let mut items = load_items(&path);
            let Some(item) = items.get_mut(idx) else {
                eprintln!("error: no item at index {}", idx);
                std::process::exit(1);
            };
            if text.is_empty() {
                item.note = None;
                println!("note cleared");
            } else {
                item.note = Some(text.clone());
                println!("note set: {}", text);
            }
            save_items(&path, &items, true);
        }
        "clear" => {
            let mut items = load_items(&path);
            let keep_pinned = args.iter().any(|a| a == "--keep-pinned");
            if keep_pinned {
                items.retain(|i| i.pinned);
            } else {
                items.clear();
            }
            save_items(&path, &items, true);
            println!(
                "history cleared{}",
                if keep_pinned { " (kept pinned items)" } else { "" }
            );
        }
        "stats" => {
            let items = load_items(&path);
            let total: usize = items.len();
            let pinned = items.iter().filter(|i| i.pinned).count();
            let images = items.iter().filter(|i| i.image.is_some()).count();
            let bytes: usize = items
                .iter()
                .map(|i| {
                    i.text.as_ref().map(|t| t.len()).unwrap_or(0)
                        + i.image.as_ref().map(|im| im.png.len()).unwrap_or(0)
                })
                .sum();
            let oldest = items.last().map(|i| fmt_time(i.time)).unwrap_or_default();
            let newest = items.first().map(|i| fmt_time(i.time)).unwrap_or_default();
            println!("items:      {}", total);
            println!("pinned:     {}", pinned);
            println!("images:     {}", images);
            println!("size:       {} KB", bytes / 1024);
            println!("newest:     {}", newest);
            println!("oldest:     {}", oldest);
        }
        _ => {
            eprintln!("error: unknown command '{}'", cmd);
            usage();
            std::process::exit(1);
        }
    }
}
