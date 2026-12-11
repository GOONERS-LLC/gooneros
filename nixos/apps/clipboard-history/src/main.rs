#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod emoji_data;
#[cfg(windows)]
mod expand;
use chrono::Datelike;
use emoji_data::{emoji_entries, EMOJI_CATEGORIES};

use std::borrow::Cow;
use std::collections::HashSet;
use std::fs;
use std::path::PathBuf;
#[cfg(target_os = "linux")]
use std::sync::atomic::{AtomicBool, Ordering};
#[cfg(target_os = "linux")]
use std::os::unix::net::{UnixListener, UnixStream};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use aes_gcm::aead::Aead;
use aes_gcm::{Aes256Gcm, KeyInit, Nonce};
use arboard::Clipboard;
use eframe::egui;
use enigo::{Direction, Enigo, Key, Keyboard, Mouse, Settings as EnigoSettings};
use global_hotkey::hotkey::{Code, HotKey, Modifiers};
use global_hotkey::{GlobalHotKeyEvent, GlobalHotKeyManager};
use rand::Rng;
use regex::Regex;
use serde::{Deserialize, Serialize};
use tray_icon::menu::accelerator::{Accelerator, Code as AccCode, Modifiers as AccMods};
use tray_icon::menu::{Menu, MenuEvent, MenuItem};
use tray_icon::{Icon, MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};

const DEFAULT_MAX_ITEMS: usize = 10_000;
const DEFAULT_POLL_MS: u64 = 400;
const DEFAULT_MAX_ITEM_CHARS: usize = 1_000_000;
const PREVIEW_LEN: usize = 120;
const ROW_HEIGHT: f32 = 30.0;
const MAX_IMAGE_BYTES: usize = 4 * 1024 * 1024;
const TOGGLE_HOTKEY: &str = "Win+Shift+V";
const PAUSE_HOTKEY: &str = "Win+Shift+P";
const QUEUE_HOTKEY: &str = "Win+Shift+C";
const PASTE_HOTKEY: &str = "Win+Shift+Q";
const KILL_HOTKEY: &str = "Win+Shift+Backspace";
const LOCK_HOTKEY: &str = "Win+Shift+L";
const PALETTE_SHORTCUT: &str = "Ctrl+Shift+P";

#[cfg(target_os = "linux")]
static SHOW_REQUESTED: AtomicBool = AtomicBool::new(false);

#[cfg(target_os = "linux")]
fn single_instance_guard() -> bool {
    let sock = App::data_dir().join("clipboard-history.sock");
    let _ = std::fs::create_dir_all(App::data_dir());
    let bind = UnixListener::bind(&sock);
    if let Ok(listener) = bind {
        std::thread::spawn(move || {
            for conn in listener.incoming() {
                if conn.is_ok() {
                    SHOW_REQUESTED.store(true, Ordering::Relaxed);
                }
            }
        });
        return true;
    }
    if UnixStream::connect(&sock).is_ok() {
        return false;
    }
    let _ = std::fs::remove_file(&sock);
    if let Ok(listener) = UnixListener::bind(&sock) {
        std::thread::spawn(move || {
            for conn in listener.incoming() {
                if conn.is_ok() {
                    SHOW_REQUESTED.store(true, Ordering::Relaxed);
                }
            }
        });
        return true;
    }
    false
}

const ACHIEVEMENTS: &[(&str, &str)] = &[
    ("first_item", "First capture"),
    ("items_10", "10 items in history"),
    ("items_100", "100 items in history"),
    ("items_1000", "History buff (1000 items)"),
    ("first_copy", "First copy"),
    ("copies_100", "100 copies made"),
    ("copies_1000", "Copy machine (1000 copies)"),
    ("first_image", "Picture perfect (first image)"),
    ("used_queue", "Queue master"),
    ("used_palette", "Command explorer"),
    ("used_trash", "Time traveler (restored from trash)"),
    ("used_emoji", "Emoji fan"),
    ("used_tts", "Spoken word"),
    ("used_findreplace", "Surgical edit"),
    ("used_combine", "Frankenstein (combined items)"),
    ("used_external", "Power user (external command)"),
    ("used_template", "Templated"),
    ("used_burn", "Burn notice"),
    ("used_grid", "Gallery view"),
    ("used_random", "Feeling lucky"),
    ("used_tags", "Tagged it"),
    ("used_extract", "Extractionist"),
    ("used_diff", "Diff-erent perspective"),
    ("used_qr", "QR artist"),
    ("used_ocr", "Sight reader"),
    ("used_note", "Noted"),
    ("used_private", "Vault dweller"),
    ("used_bundle", "Sync smuggler"),
    ("used_files", "File hoarder"),
    ("used_markdown", "Marked down"),
    ("used_plain", "Plain Jane"),
    ("used_secure", "PIN protected"),
];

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

#[derive(Serialize, Deserialize, Clone)]
struct Rule {
    pattern: String,
    action: String,
}

#[derive(Serialize, Deserialize, Clone)]
struct Snippet {
    name: String,
    text: String,
}

#[derive(Serialize, Deserialize)]
struct Settings {
    max_items: usize,
    poll_ms: u64,
    max_item_chars: usize,
    retention_days: u64,
    auto_paste: bool,
    start_hidden: bool,
    autostart: bool,
    paused: bool,
    dark: bool,
    system_theme: bool,
    font_scale: f32,
    regex_search: bool,
    ignore_apps: String,
    ignore_patterns: String,
    auto_pin_patterns: String,
    dedupe_secs: u64,
    sort_mode: usize,
    rules: Vec<Rule>,
    encrypt: bool,
    keep_pinned_only: bool,
    #[serde(default)]
    external_cmd: String,
    #[serde(default)]
    accent: Option<[u8; 3]>,
    #[serde(default)]
    large_print: bool,
    #[serde(default)]
    fuzzy_search: bool,
    #[serde(default)]
    data_dir_override: Option<String>,
    #[serde(default)]
    paste_methods: String,
    #[serde(default)]
    pin_hash: Option<String>,
    #[serde(default)]
    lock_on_hide: bool,
    #[serde(default)]
    toast_on_capture: bool,
    #[serde(default)]
    capture_rich_text: bool,
    #[serde(default)]
    capture_files: bool,
    #[serde(default)]
    smart_sections: bool,
    #[serde(default)]
    snippet_expand: bool,
    #[serde(default)]
    expand_trigger: String,
    #[serde(default)]
    ocr_cmd: String,
    #[serde(default)]
    auto_redact: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            max_items: DEFAULT_MAX_ITEMS,
            poll_ms: DEFAULT_POLL_MS,
            max_item_chars: DEFAULT_MAX_ITEM_CHARS,
            retention_days: 0,
            auto_paste: false,
            start_hidden: false,
            autostart: false,
            paused: false,
            dark: false,
            system_theme: true,
            font_scale: 1.0,
            regex_search: false,
            ignore_apps: String::new(),
            ignore_patterns: String::new(),
            auto_pin_patterns: String::new(),
            dedupe_secs: 0,
            sort_mode: 0,
            rules: Vec::new(),
            encrypt: false,
            keep_pinned_only: false,
            external_cmd: String::new(),
            accent: None,
            large_print: false,
            fuzzy_search: false,
            data_dir_override: None,
            paste_methods: String::new(),
            pin_hash: None,
            lock_on_hide: false,
            toast_on_capture: false,
            capture_rich_text: true,
            capture_files: true,
            smart_sections: true,
            snippet_expand: false,
            expand_trigger: ";".into(),
            ocr_cmd: "tesseract".into(),
            auto_redact: false,
        }
    }
}

struct App {
    items: Vec<Item>,
    next_id: u64,
    filter: String,
    regex_on: bool,
    selected: Option<usize>,
    multi: HashSet<u64>,
    confirm_clear: bool,
    clipboard: Clipboard,
    last_text: Option<String>,
    last_image: Option<(usize, usize, u64)>,
    window_visible: bool,
    data_file: PathBuf,
    settings_file: PathBuf,
    settings: Settings,
    status: Option<String>,
    show_settings: bool,
    show_snippets: bool,
    show_emoji: bool,
    show_stats: bool,
    emoji_cat: usize,
    emoji_search: String,
    view_item: Option<u64>,
    snippets: Vec<Snippet>,
    snippet_name: String,
    snippet_text: String,
    rules_editor: String,
    pending_paste: Option<Instant>,
    enigo: Option<Enigo>,
    hotkey_toggle: Option<HotKey>,
    hotkey_pause: Option<HotKey>,
    hotkey_queue: Option<HotKey>,
    hotkey_paste: Option<HotKey>,
    hotkey_kill: Option<HotKey>,
    hotkey_lock: Option<HotKey>,
    queue: Vec<String>,
    show_palette: bool,
    palette_filter: String,
    palette_sel: usize,
    first_frame: bool,
    last_prune: Instant,
    thumbs: std::collections::HashMap<u64, egui::TextureHandle>,
    last_capture_text: Option<String>,
    last_capture_time: u64,
    app_filter: bool,
    recent_searches: Vec<String>,
    tag_filter: String,
    tag_input: String,
    tag_target: Option<u64>,
    show_tag_dialog: bool,
    trash: Vec<Item>,
    trash_file: PathBuf,
    show_trash: bool,
    last_deleted: Vec<Item>,
    show_findreplace: bool,
    fr_find: String,
    fr_repl: String,
    fr_target: Option<u64>,
    show_grid: bool,
    achievements: Vec<String>,
    ach_file: PathBuf,
    lifetime_added: u64,
    lifetime_copies: u64,
    locked: bool,
    pin_input: String,
    show_diff: bool,
    diff_pair: Option<(u64, u64)>,
    show_markdown: bool,
    last_notified_ts: u64,
    last_files: Option<Vec<String>>,
    show_extract: bool,
    extract_title: String,
    extract_items: Vec<String>,
    note_target: Option<u64>,
    note_input: String,
    show_note_dialog: bool,
    pin_new: String,
}

impl App {
    fn new(
        cc: &eframe::CreationContext<'_>,
        hotkeys: [HotKey; 6],
    ) -> Self {
        let default_dir = dirs::data_dir().unwrap_or_else(|| PathBuf::from("."));
        let mut data_dir = default_dir.clone();
        let settings_file = data_dir.join("clipboard_settings.json");

        let mut settings: Settings = fs::read(&settings_file)
            .ok()
            .and_then(|raw| serde_json::from_slice(&raw).ok())
            .unwrap_or_default();
        if let Some(over) = &settings.data_dir_override {
            if !over.trim().is_empty() {
                data_dir = PathBuf::from(over.trim());
                let settings_file = data_dir.join("clipboard_settings.json");
                settings = fs::read(&settings_file)
                    .ok()
                    .and_then(|raw| serde_json::from_slice(&raw).ok())
                    .unwrap_or(settings);
            }
        }
        let data_file = data_dir.join("clipboard_history.json");
        let items = Self::load_items(&data_file);
        let items = {
            let mut seen = HashSet::new();
            let mut next = items.iter().map(|i| i.id).max().unwrap_or(0) + 1;
            let mut fixed = items;
            for it in fixed.iter_mut() {
                if it.id == 0 || !seen.insert(it.id) {
                    it.id = next;
                    next += 1;
                }
            }
            fixed
        };
        let next_id = items.iter().map(|i| i.id).max().unwrap_or(0) + 1;

        Self::rotate_backup(&data_file);
        let mut trash_file = data_dir.clone();
        trash_file.push("clipboard_trash.json");
        let trash = Self::load_trash(&trash_file);
        let mut ach_file = data_dir.clone();
        ach_file.push("clipboard_stats.json");
        let (achievements, lifetime_added, lifetime_copies) = Self::load_stats(&ach_file);

        let mut clipboard = Clipboard::new().expect("failed to access system clipboard");
        let last_text = clipboard.get_text().ok();
        let last_image = clipboard
            .get_image()
            .ok()
            .map(|i| (i.width, i.height, fnv1a(&i.bytes)));

        let start_hidden = settings.start_hidden
            || std::env::args().any(|a| a == "--hidden" || a == "-h");

        let manager = GlobalHotKeyManager::new();
        let hotkey_toggle = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[0]);
                Some(hotkeys[0])
            }
            Err(_) => None,
        };
        let hotkey_pause = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[1]);
                Some(hotkeys[1])
            }
            Err(_) => None,
        };
        let hotkey_queue = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[2]);
                Some(hotkeys[2])
            }
            Err(_) => None,
        };
        let hotkey_paste = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[3]);
                Some(hotkeys[3])
            }
            Err(_) => None,
        };
        let hotkey_kill = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[4]);
                Some(hotkeys[4])
            }
            Err(_) => None,
        };
        let hotkey_lock = match &manager {
            Ok(m) => {
                let _ = m.register(hotkeys[5]);
                Some(hotkeys[5])
            }
            Err(_) => None,
        };
        if let Ok(m) = manager {
            let _ = Box::leak(Box::new(m));
        }

        let enigo = Enigo::new(&EnigoSettings::default()).ok();
        let rules_editor = settings
            .rules
            .iter()
            .map(|r| format!("{}|{}", r.pattern, r.action))
            .collect::<Vec<_>>()
            .join("\n");

        let _ = cc;
        let expander_running = settings.snippet_expand;
        if expander_running {
            Self::sync_expander(&settings.expand_trigger, &[]);
            Self::expander_start();
        }
        Self {
            items,
            next_id,
            filter: String::new(),
            regex_on: settings.regex_search,
            selected: None,
            multi: HashSet::new(),
            confirm_clear: false,
            clipboard,
            last_text,
            last_image,
            window_visible: !start_hidden,
            data_file,
            settings_file,
            settings,
            status: Some(format!(
                "{} toggle · {} pause · {} queue · {} paste · {} kill · {} lock",
                TOGGLE_HOTKEY, PAUSE_HOTKEY, QUEUE_HOTKEY, PASTE_HOTKEY, KILL_HOTKEY, LOCK_HOTKEY
            )),
            show_settings: false,
            show_snippets: false,
            show_emoji: false,
            show_stats: false,
            emoji_cat: 0,
            emoji_search: String::new(),
            view_item: None,
            snippets: Vec::new(),
            snippet_name: String::new(),
            snippet_text: String::new(),
            rules_editor,
            pending_paste: None,
            enigo,
            hotkey_toggle,
            hotkey_pause,
            hotkey_queue,
            hotkey_paste,
            hotkey_kill,
            hotkey_lock,
            queue: Vec::new(),
            show_palette: false,
            palette_filter: String::new(),
            palette_sel: 0,
            first_frame: true,
            last_prune: Instant::now(),
            thumbs: std::collections::HashMap::new(),
            last_capture_text: None,
            last_capture_time: 0,
            app_filter: false,
            recent_searches: Vec::new(),
            tag_filter: String::new(),
            tag_input: String::new(),
            tag_target: None,
            show_tag_dialog: false,
            trash,
            trash_file,
            show_trash: false,
            last_deleted: Vec::new(),
            show_findreplace: false,
            fr_find: String::new(),
            fr_repl: String::new(),
            fr_target: None,
            show_grid: false,
            achievements,
            ach_file,
            lifetime_added,
            lifetime_copies,
            locked: false,
            pin_input: String::new(),
            show_diff: false,
            diff_pair: None,
            show_markdown: false,
            last_notified_ts: 0,
            last_files: None,
            show_extract: false,
            extract_title: String::new(),
            extract_items: Vec::new(),
            note_target: None,
            note_input: String::new(),
            show_note_dialog: false,
            pin_new: String::new(),
        }
    }

    fn data_dir() -> PathBuf {
        dirs::data_dir().unwrap_or_else(|| PathBuf::from("."))
    }

    fn resolved_dir(&self) -> PathBuf {
        self.settings
            .data_dir_override
            .as_deref()
            .filter(|s| !s.trim().is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(Self::data_dir)
    }

    fn sync_expander(trigger: &str, snippets: &[Snippet]) {
        #[cfg(windows)]
        {
            if let Ok(mut t) = expand::TRIGGER.lock() {
                *t = trigger.to_string();
            }
            if let Ok(mut s) = expand::SNIPPETS.lock() {
                *s = snippets
                    .iter()
                    .map(|sn| (sn.name.clone(), sn.text.clone()))
                    .collect();
            }
        }
        #[cfg(not(windows))]
        {
            let _ = (trigger, snippets);
        }
    }

    fn expander_start() {
        #[cfg(windows)]
        expand::start();
    }

    fn expander_stop() {
        #[cfg(windows)]
        expand::stop();
    }

    fn notify_now(&mut self, title: &str, body: &str) {
        if !self.settings.toast_on_capture {
            return;
        }
        let now = Self::now();
        if now.saturating_sub(self.last_notified_ts) < 3 {
            return;
        }
        self.last_notified_ts = now;
        notify(title, body);
    }

    fn lock_now(&mut self, ctx: &egui::Context) {
        self.locked = true;
        self.pin_input.clear();
        if self.window_visible {
            ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true));
        }
        self.maybe_unlock("used_private");
        self.status = Some("Locked — recording paused".into());
    }

    fn unlock(&mut self, pin: &str) -> bool {
        let Some(hash) = &self.settings.pin_hash else {
            self.locked = false;
            self.maybe_unlock("used_secure");
            return true;
        };
        if pin.trim().is_empty() {
            return false;
        }
        let candidate = hash_of(pin.trim(), "sha256");
        if &candidate == hash {
            self.locked = false;
            self.pin_input.clear();
            self.maybe_unlock("used_secure");
            self.status = Some("Unlocked".into());
            true
        } else {
            self.pin_input.clear();
            self.status = Some("Wrong PIN".into());
            false
        }
    }

    fn set_pin(&mut self, pin: &str) {
        if pin.trim().is_empty() {
            self.settings.pin_hash = None;
            self.save_settings();
            self.status = Some("PIN removed".into());
        } else {
            self.settings.pin_hash = Some(hash_of(pin.trim(), "sha256"));
            self.save_settings();
            self.status = Some(format!("PIN set — lock with {}", LOCK_HOTKEY));
        }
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

    fn ensure_parent(path: &PathBuf) {
        if let Some(dir) = path.parent() {
            let _ = fs::create_dir_all(dir);
        }
    }

    fn save_items(&self) {
        let json = serde_json::to_vec(&self.items).unwrap_or_default();
        let out = if self.settings.encrypt {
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
        Self::ensure_parent(&self.data_file);
        let _ = fs::write(&self.data_file, out);
    }

    fn save_settings(&self) {
        Self::ensure_parent(&self.settings_file);
        let _ = fs::write(&self.settings_file, serde_json::to_vec(&self.settings).unwrap_or_default());
    }

    fn load_trash(path: &PathBuf) -> Vec<Item> {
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

    fn save_trash(&self) {
        let json = serde_json::to_vec(&self.trash).unwrap_or_default();
        let out = if self.settings.encrypt {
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
        Self::ensure_parent(&self.trash_file);
        let _ = fs::write(&self.trash_file, out);
    }

    fn load_stats(path: &PathBuf) -> (Vec<String>, u64, u64) {
        #[derive(serde::Deserialize)]
        struct StatsFile {
            achievements: Vec<String>,
            lifetime_added: u64,
            lifetime_copies: u64,
        }
        match fs::read(path).ok().and_then(|r| serde_json::from_slice::<StatsFile>(&r).ok()) {
            Some(s) => (s.achievements, s.lifetime_added, s.lifetime_copies),
            None => (Vec::new(), 0, 0),
        }
    }

    fn save_stats(&self) {
        #[derive(serde::Serialize)]
        struct StatsFile<'a> {
            achievements: &'a [String],
            lifetime_added: u64,
            lifetime_copies: u64,
        }
        let f = StatsFile {
            achievements: &self.achievements,
            lifetime_added: self.lifetime_added,
            lifetime_copies: self.lifetime_copies,
        };
        Self::ensure_parent(&self.ach_file);
        let _ = fs::write(&self.ach_file, serde_json::to_vec(&f).unwrap_or_default());
    }

    fn maybe_unlock(&mut self, key: &str) {
        if self.achievements.iter().any(|k| k == key) {
            return;
        }
        self.achievements.push(key.to_string());
        self.save_stats();
        let name = ACHIEVEMENTS
            .iter()
            .find(|(k, _)| *k == key)
            .map(|(_, n)| *n)
            .unwrap_or(key);
        self.status = Some(format!("Achievement unlocked: {}", name));
    }

    fn random_item(&mut self, ctx: &egui::Context) {
        let texts: Vec<String> = self.items.iter().filter_map(|i| i.text.clone()).collect();
        if texts.is_empty() {
            self.status = Some("No text items to choose from".into());
            return;
        }
        let pick = texts[rand::thread_rng().gen_range(0..texts.len())].clone();
        self.copy_text(ctx, pick);
        self.maybe_unlock("used_random");
        self.status = Some("Random item copied".into());
    }

    fn rotate_backup(path: &PathBuf) {
        let non_empty = |p: &PathBuf| p.exists() && fs::metadata(p).map(|m| m.len() > 0).unwrap_or(false);
        if !non_empty(path) {
            return;
        }
        let mut bak: Vec<PathBuf> = Vec::new();
        for i in 1..=3 {
            let mut n = path.clone();
            n.set_extension(format!("bak{}", i));
            bak.push(n);
        }
        let _ = fs::remove_file(&bak[2]);
        if non_empty(&bak[1]) {
            let _ = fs::rename(&bak[1], &bak[2]);
        }
        if non_empty(&bak[0]) {
            let _ = fs::rename(&bak[0], &bak[1]);
        }
        let _ = fs::copy(path, &bak[0]);
    }

    fn human_bytes(n: u64) -> String {
        if n >= 1_073_741_824 {
            format!("{:.1} GB", n as f64 / 1073741824.0)
        } else if n >= 1_048_576 {
            format!("{:.1} MB", n as f64 / 1048576.0)
        } else if n >= 1024 {
            format!("{:.1} KB", n as f64 / 1024.0)
        } else {
            format!("{} B", n)
        }
    }

    fn restore_item(&mut self, id: u64) {
        if let Some(pos) = self.trash.iter().position(|i| i.id == id) {
            let item = self.trash.remove(pos);
            self.items.insert(0, item);
            self.save_items();
            self.save_trash();
            self.maybe_unlock("used_trash");
            self.status = Some("Item restored".into());
        }
    }

    fn undo_delete(&mut self) {
        if self.last_deleted.is_empty() {
            self.status = Some("Nothing to undo".into());
            return;
        }
        let mut restored = std::mem::take(&mut self.last_deleted);
        restored.reverse();
        for item in restored {
            if !self.items.iter().any(|i| i.id == item.id) {
                self.items.insert(0, item);
            }
        }
        self.save_items();
        self.maybe_unlock("used_trash");
        self.status = Some("Last deletion undone".into());
    }

    fn empty_trash(&mut self) {
        self.trash.clear();
        self.save_trash();
        self.status = Some("Trash emptied".into());
    }

    fn run_external(&self, text: &str) -> Option<String> {
        let tmpl = self.settings.external_cmd.trim();
        if tmpl.is_empty() {
            return None;
        }
        let cmd = tmpl.replace("{clip}", text);
        let out = if cfg!(windows) {
            std::process::Command::new("cmd").args(["/C", &cmd]).output().ok()?
        } else {
            std::process::Command::new("sh").args(["-c", &cmd]).output().ok()?
        };
        let stdout = String::from_utf8_lossy(&out.stdout);
        if stdout.trim().is_empty() && !out.stderr.is_empty() {
            return Some(String::from_utf8_lossy(&out.stderr).trim().to_string());
        }
        Some(stdout.trim().to_string())
    }

    fn combine_selected(&mut self, ctx: &egui::Context) {
        let ids: Vec<u64> = self.multi.iter().copied().collect();
        if ids.len() < 2 {
            self.status = Some("Ctrl+click at least 2 items first".into());
            return;
        }
        let mut parts: Vec<String> = Vec::new();
        for item in &self.items {
            if ids.contains(&item.id) {
                if let Some(t) = &item.text {
                    parts.push(t.clone());
                } else if item.image.is_some() {
                    parts.push("[image]".into());
                }
            }
        }
        if parts.is_empty() {
            self.status = Some("No text to combine".into());
            return;
        }
        self.copy_text(ctx, parts.join("\n"));
        self.maybe_unlock("used_combine");
        self.status = Some(format!("Combined {} items and copied", parts.len()));
    }

    fn findreplace_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_findreplace;
        let Some(text) = self
            .fr_target
            .and_then(|id| self.items.iter().find(|i| i.id == id))
            .and_then(|i| i.text.clone())
        else {
            if self.show_findreplace {
                self.show_findreplace = false;
                self.status = Some("No text item selected for find & replace".into());
            }
            return;
        };
        egui::Window::new("Find & replace")
            .open(&mut open)
            .default_size([360.0, 170.0])
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let label = ui.label("Find:");
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.fr_find)
                            .id(egui::Id::new("fr_find"))
                            .hint_text("text to find"),
                    );
                    resp.labelled_by(label.id);
                });
                ui.horizontal(|ui| {
                    let label = ui.label("Replace with:");
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.fr_repl)
                            .id(egui::Id::new("fr_repl"))
                            .hint_text("replacement"),
                    );
                    resp.labelled_by(label.id);
                });
                let count = if self.fr_find.is_empty() {
                    0
                } else {
                    text.matches(&self.fr_find).count()
                };
                ui.label(format!(
                    "{} occurrence{} found",
                    count,
                    if count == 1 { "" } else { "s" }
                ));
                ui.horizontal(|ui| {
                    if ui.add_enabled(!self.fr_find.is_empty(), egui::Button::new("Copy result")).clicked() {
                        let out = text.replace(&self.fr_find, &self.fr_repl);
                        self.copy_text(ctx, out);
                        self.maybe_unlock("used_findreplace");
                        self.status = Some(format!("Replaced {} occurrence{}", count, if count == 1 { "" } else { "s" }));
                        self.show_findreplace = false;
                    }
                    if ui.add_enabled(!self.fr_find.is_empty(), egui::Button::new("Update item")).clicked() {
                        if let Some(found) = self.items.iter_mut().find(|i| i.id == self.fr_target.unwrap_or(0)) {
                            if let Some(t) = &mut found.text {
                                let before = t.clone();
                                *t = before.replace(&self.fr_find, &self.fr_repl);
                            }
                        }
                        self.save_items();
                        self.status = Some("Item updated in history".into());
                        self.show_findreplace = false;
                    }
                    if ui.button("Close").clicked() {
                        self.show_findreplace = false;
                    }
                });
            });
        if !open {
            self.show_findreplace = false;
        }
    }

    fn now() -> u64 {
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0)
    }

    fn poll_clipboard(&mut self) {
        if self.settings.paused || self.locked {
            return;
        }
        let files = if self.settings.capture_files {
            get_files_clipboard()
        } else {
            None
        };
        if let Some(files) = files {
            if !files.is_empty() && self.last_files.as_deref() != Some(files.as_slice()) {
                let app = focused_window_title();
                if !self.is_ignored("", app.as_deref()) {
                    self.add_files(files.clone(), app);
                }
                self.last_files = Some(files);
                self.last_text = None;
                self.last_image = None;
            }
            return;
        }
        self.last_files = None;
        if let Ok(text) = self.clipboard.get_text() {
            if !text.is_empty() && self.last_text.as_deref() != Some(text.as_str()) {
                let app = focused_window_title();
                if !self.is_ignored(&text, app.as_deref()) {
                    let flood = self.settings.dedupe_secs > 0
                        && self.last_capture_text.as_deref() == Some(text.as_str())
                        && Self::now().saturating_sub(self.last_capture_time) < self.settings.dedupe_secs;
                    if !flood {
                        let html = if self.settings.capture_rich_text {
                            get_html_clipboard()
                        } else {
                            None
                        };
                        let mut t = self.apply_rules(text.clone());
                        if self.settings.auto_redact {
                            t = Self::redact_cards(&t);
                        }
                        let truncated: String = t.chars().take(self.settings.max_item_chars).collect();
                        if !truncated.is_empty() {
                            self.add_text_html(truncated.clone(), html, app);
                            self.last_capture_text = Some(truncated);
                            self.last_capture_time = Self::now();
                            self.notify_now("Clipboard captured", "New text added to history");
                        }
                    }
                }
            }
            self.last_text = Some(text);
        } else if let Ok(img) = self.clipboard.get_image() {
            let h = fnv1a(&img.bytes);
            if Some((img.width, img.height, h)) != self.last_image {
                let app = focused_window_title();
                if !self.is_ignored("", app.as_deref()) {
                    self.add_image(&img, app);
                    self.notify_now("Clipboard captured", "Image added to history");
                }
                self.last_image = Some((img.width, img.height, h));
            }
        } else {
            self.last_text = None;
            self.last_image = None;
        }
    }

    fn is_ignored(&self, text: &str, app: Option<&str>) -> bool {
        if let Some(title) = app {
            let title = title.to_lowercase();
            if self
                .settings
                .ignore_apps
                .split(',')
                .map(|s| s.trim().to_lowercase())
                .filter(|s| !s.is_empty())
                .any(|token| title.contains(&token))
            {
                return true;
            }
        }
        if !text.is_empty() {
            for pat in self.settings.ignore_patterns.lines() {
                let pat = pat.trim();
                if pat.is_empty() {
                    continue;
                }
                if let Ok(re) = Regex::new(pat) {
                    if re.is_match(text) {
                        return true;
                    }
                }
            }
        }
        false
    }

    fn should_auto_pin(&self, text: &str) -> bool {
        self.settings
            .auto_pin_patterns
            .lines()
            .map(|l| l.trim())
            .filter(|l| !l.is_empty())
            .any(|pat| {
                Regex::new(pat)
                    .map(|re| re.is_match(text))
                    .unwrap_or(false)
            })
    }

    fn apply_rules(&self, text: String) -> String {
        let mut out = text;
        for rule in &self.settings.rules {
            if let Ok(re) = Regex::new(&rule.pattern) {
                if re.is_match(&out) {
                    match rule.action.as_str() {
                        "lower" => out = out.to_lowercase(),
                        "upper" => out = out.to_uppercase(),
                        "trim" => out = out.trim().to_string(),
                        "nospace" => out = out.replace(' ', ""),
                        "cap" => {
                            let mut c = out.chars();
                            out = match c.next() {
                                Some(f) => f.to_uppercase().collect::<String>() + c.as_str(),
                                None => String::new(),
                            }
                        }
                        "collapse" => {
                            out = out.split_whitespace().collect::<Vec<_>>().join(" ");
                        }
                        "oneline" => out = out.replace('\n', " "),
                        "redact" => out = Self::redact_cards(&out),
                        "dedupelines" => {
                            let mut seen = std::collections::HashSet::new();
                            out = out
                                .lines()
                                .filter(|l| seen.insert(l.to_string()))
                                .collect::<Vec<_>>()
                                .join("\n");
                        }
                        "urlonly" => {
                            if let Some(u) = extract_urls(&out).into_iter().next() {
                                out = u;
                            }
                        }
                        "emailonly" => {
                            if let Some(e) = extract_emails(&out).into_iter().next() {
                                out = e;
                            }
                        }
                        _ => {}
                    }
                }
            }
        }
        out
    }

    fn add_text(&mut self, text: String, app: Option<String>) {
        self.add_text_html(text, None, app);
    }

    fn add_text_html(&mut self, text: String, html: Option<String>, app: Option<String>) {
        let id = self.next_id;
        self.next_id += 1;
        if let Some(existing) = self.items.iter().position(|i| i.text.as_deref() == Some(&text)) {
            if !self.items[existing].pinned {
                self.items.remove(existing);
            } else {
                let item = self.items.remove(existing);
                self.items.insert(0, item);
                self.prune();
                self.save_items();
                return;
            }
        }
        let pinned = self.should_auto_pin(&text);
        self.items.insert(
            0,
            Item {
                id,
                text: Some(text),
                image: None,
                hash: None,
                pinned,
                time: Self::now(),
                copies: 0,
                app,
                burn: false,
                tags: Vec::new(),
                note: None,
                html,
                files: Vec::new(),
            },
        );
        self.prune();
        self.save_items();
        self.lifetime_added += 1;
        self.save_stats();
        self.maybe_unlock("first_item");
        let n = self.items.len();
        for (key, target) in [("items_10", 10), ("items_100", 100), ("items_1000", 1000)] {
            if n >= target {
                self.maybe_unlock(key);
            }
        }
    }

    fn add_files(&mut self, files: Vec<String>, app: Option<String>) {
        if files.is_empty() {
            return;
        }
        let id = self.next_id;
        self.next_id += 1;
        self.items.insert(
            0,
            Item {
                id,
                text: None,
                image: None,
                hash: None,
                pinned: false,
                time: Self::now(),
                copies: 0,
                app,
                burn: false,
                tags: Vec::new(),
                note: None,
                html: None,
                files,
            },
        );
        self.prune();
        self.save_items();
        self.lifetime_added += 1;
        self.save_stats();
        self.maybe_unlock("first_item");
        self.maybe_unlock("used_files");
        self.status = Some("File list captured".into());
        self.notify_now(
            "Clipboard captured",
            "File list copied to clipboard history",
        );
    }

    fn add_image(&mut self, img: &arboard::ImageData, app: Option<String>) {
        if img.bytes.len() > MAX_IMAGE_BYTES {
            return;
        }
        let rgba = img.bytes.to_vec();
        let encoded = image::RgbaImage::from_raw(img.width as u32, img.height as u32, rgba)
            .and_then(|im| {
                let mut c = std::io::Cursor::new(Vec::new());
                image::DynamicImage::ImageRgba8(im)
                    .write_to(&mut c, image::ImageFormat::Png)
                    .ok()?;
                Some(c.into_inner())
            });
        let Some(png) = encoded else { return };
        let h = fnv1a(&png);
        if let Some(existing) = self.items.iter().position(|i| i.hash == Some(h)) {
            if !self.items[existing].pinned {
                self.items.remove(existing);
            } else {
                let item = self.items.remove(existing);
                self.items.insert(0, item);
                self.prune();
                self.save_items();
                return;
            }
        }
        let id = self.next_id;
        self.next_id += 1;
        self.items.insert(
            0,
            Item {
                id,
                text: None,
                image: Some(StoredImage {
                    png,
                    w: img.width as u32,
                    h: img.height as u32,
                }),
                hash: Some(h),
                pinned: false,
                time: Self::now(),
                copies: 0,
                app,
                burn: false,
                tags: Vec::new(),
                note: None,
                html: None,
                files: Vec::new(),
            },
        );
        self.prune();
        self.save_items();
        self.lifetime_added += 1;
        self.save_stats();
        self.maybe_unlock("first_image");
    }

    fn prune(&mut self) {
        self.items.truncate(self.settings.max_items);
    }

    fn retention_prune(&mut self) {
        if self.settings.retention_days == 0 {
            return;
        }
        let cutoff = Self::now() - self.settings.retention_days * 86400;
        let before = self.items.len();
        self.items.retain(|i| i.pinned || i.time >= cutoff);
        if self.items.len() != before {
            self.save_items();
            self.status = Some(format!("Pruned {} old item(s)", before - self.items.len()));
        }
    }

    fn filtered(&self) -> Vec<Item> {
        let mut pinned: Vec<Item> = Vec::new();
        let mut rest: Vec<Item> = Vec::new();
        for item in &self.items {
            if self.matches(item) {
                if item.pinned {
                    pinned.push(item.clone());
                } else {
                    rest.push(item.clone());
                }
            }
        }
        match self.settings.sort_mode {
            1 => rest.sort_by_key(|i| i.time),
            2 => rest.sort_by(|a, b| b.copies.cmp(&a.copies).then(b.time.cmp(&a.time))),
            _ => {}
        }
        pinned.extend(rest);
        pinned
    }

    fn matches(&self, item: &Item) -> bool {
        if self.app_filter {
            let title = focused_window_title().unwrap_or_default();
            let matches_app = item
                .app
                .as_deref()
                .map(|a| !title.is_empty() && a.eq_ignore_ascii_case(&title))
                .unwrap_or(false);
            if !matches_app {
                return false;
            }
        }
        if !self.tag_filter.is_empty()
            && !item.tags.iter().any(|t| t.eq_ignore_ascii_case(&self.tag_filter))
        {
            return false;
        }
        let q = self.filter.trim();
        if q.is_empty() {
            return true;
        }
        let mut words: Vec<String> = Vec::new();
        let mut from: Option<String> = None;
        let mut kind: Option<String> = None;
        let mut pinned: Option<bool> = None;
        let mut older_days: Option<u64> = None;
        let mut tag: Option<String> = None;
        for tok in q.split_whitespace() {
            if let Some(v) = tok.strip_prefix("from:") {
                from = Some(v.to_lowercase());
            } else if let Some(v) = tok.strip_prefix("type:") {
                kind = Some(v.to_lowercase());
            } else if let Some(v) = tok.strip_prefix("pinned:") {
                pinned = v.parse().ok();
            } else if let Some(v) = tok.strip_prefix("older:") {
                older_days = v.parse().ok();
            } else if let Some(v) = tok.strip_prefix("tag:") {
                tag = Some(v.to_lowercase());
            } else {
                words.push(tok.to_lowercase());
            }
        }
        if let Some(f) = from {
            let app = item.app.as_deref().unwrap_or("").to_lowercase();
            if !app.contains(&f) {
                return false;
            }
        }
        if let Some(k) = kind {
            let ok = match k.as_str() {
                "link" | "url" => item
                    .text
                    .as_deref()
                    .map(|t| find_url(t).is_some())
                    .unwrap_or(false),
                "image" | "img" => item.image.is_some(),
                "text" => item.text.is_some(),
                _ => false,
            };
            if !ok {
                return false;
            }
        }
        if let Some(p) = pinned {
            if item.pinned != p {
                return false;
            }
        }
        if let Some(d) = older_days {
            if Self::now().saturating_sub(item.time) < d.saturating_mul(86400) {
                return false;
            }
        }
        if let Some(t) = tag {
            if !item.tags.iter().any(|x| x.to_lowercase() == t) {
                return false;
            }
        }
        let text = item.text.as_deref().unwrap_or("[image]");
        if words.is_empty() {
            return true;
        }
        if self.regex_on {
            match Regex::new(&words.join(" ")) {
                Ok(re) => re.is_match(text),
                Err(_) => text.to_lowercase().contains(&words.join(" ").to_lowercase()),
            }
        } else if self.settings.fuzzy_search {
            words.iter().all(|w| fuzzy_match(w, text))
        } else {
            words
                .iter()
                .all(|w| text.to_lowercase().contains(w))
        }
    }

    fn copy_item(&mut self, ctx: &egui::Context, idx: usize) {
        let items = self.filtered();
        let Some(item) = items.get(idx).cloned() else { return };
        let copied = if !item.files.is_empty() {
            set_files_clipboard(&item.files)
                || self.clipboard.set_text(item.files.join("\n")).is_ok()
        } else if let Some(text) = &item.text {
            match (&item.html, self.settings.capture_rich_text) {
                (Some(html), _) => self.clipboard.set_html(html, Some(text)).is_ok(),
                _ => self.clipboard.set_text(text.clone()).is_ok(),
            }
        } else if let Some(img) = &item.image {
            self.copy_image(img)
        } else {
            false
        };
        if copied {
            if let Some(found) = self.items.iter_mut().find(|i| i.id == item.id) {
                found.copies += 1;
            }
            self.save_items();
            self.lifetime_copies += 1;
            self.save_stats();
            self.maybe_unlock("first_copy");
            for (key, target) in [("copies_100", 100), ("copies_1000", 1000)] {
                if self.lifetime_copies >= target {
                    self.maybe_unlock(key);
                }
            }
            self.last_text = item.text.clone();
            if item.burn {
                let id = item.id;
                self.items.retain(|i| i.id != id);
                self.multi.remove(&id);
                self.thumbs.remove(&id);
                self.status = Some("Copied and deleted (burn item)".into());
                self.save_items();
                self.maybe_unlock("used_burn");
            } else {
                self.status = Some("Copied to clipboard".into());
            }
            if self.settings.auto_paste {
                ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true));
                self.pending_paste = Some(Instant::now() + Duration::from_millis(250));
            }
        }
    }

    fn copy_item_plain(&mut self, ctx: &egui::Context, idx: usize) {
        let items = self.filtered();
        let Some(item) = items.get(idx).cloned() else { return };
        if let Some(text) = &item.text {
            let plain: String = text
                .split_whitespace()
                .collect::<Vec<_>>()
                .join(" ")
                .trim()
                .to_string();
            self.copy_text(ctx, plain);
            self.maybe_unlock("used_plain");
            self.status = Some("Copied as plain text".into());
        } else if !item.files.is_empty() {
            self.copy_text(ctx, item.files.join("\n"));
            self.status = Some("Copied file paths as text".into());
        }
    }

    fn qr_to_clipboard(&mut self, text: &str) -> bool {
        let Some(png) = qr_png(text) else {
            return false;
        };
        let Some(rgba) = image::load_from_memory(&png).ok().map(|im| im.to_rgba8()) else {
            return false;
        };
        let data = arboard::ImageData {
            width: rgba.width() as usize,
            height: rgba.height() as usize,
            bytes: Cow::Owned(rgba.into_raw()),
        };
        self.clipboard.set_image(data).is_ok()
    }

    fn open_diff(&mut self, a: u64, b: u64) {
        self.diff_pair = Some((a, b));
        self.show_diff = true;
        self.maybe_unlock("used_diff");
    }

    fn ocr_item(&mut self, ctx: &egui::Context, id: u64) {
        let Some(item) = self.items.iter().find(|i| i.id == id) else { return };
        let Some(img) = &item.image else { return };
        let cmd = self.settings.ocr_cmd.trim();
        if cmd.is_empty() {
            self.status = Some("Set an OCR command in Settings first".into());
            return;
        }
        match ocr_image(&img.png, cmd) {
            Some(text) if !text.is_empty() => {
                self.copy_text(ctx, text.clone());
                self.add_text(text, None);
                self.maybe_unlock("used_ocr");
                self.status = Some("OCR text copied and added to history".into());
            }
            _ => {
                self.status = Some(
                    "OCR failed — is tesseract installed? (Settings → OCR command)".into(),
                );
            }
        }
    }

    fn qr_read_item(&mut self, ctx: &egui::Context, id: u64) {
        let Some(item) = self.items.iter().find(|i| i.id == id) else { return };
        let Some(img) = &item.image else { return };
        match qr_decode(&img.png) {
            Some(data) => {
                self.copy_text(ctx, data);
                self.maybe_unlock("used_qr");
                self.status = Some("QR code decoded and copied".into());
            }
            None => {
                self.status = Some("No QR code found in the image".into());
            }
        }
    }

    fn diff_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_diff;
        let Some((a, b)) = self.diff_pair else { return };
        let ta = self.items.iter().find(|i| i.id == a).and_then(|i| i.text.clone());
        let tb = self.items.iter().find(|i| i.id == b).and_then(|i| i.text.clone());
        let Some(ta) = ta else {
            self.show_diff = false;
            return;
        };
        let tb = tb.unwrap_or_default();
        let diff = simple_diff(&ta, &tb);
        egui::Window::new("Diff")
            .open(&mut open)
            .default_size([560.0, 400.0])
            .show(ctx, |ui| {
                ui.label(format!("{} added · {} removed", tb.lines().count().saturating_sub(ta.lines().count()).max(0), ta.lines().count().saturating_sub(tb.lines().count()).max(0)));
                let mut s = diff.clone();
                ui.add(
                    egui::TextEdit::multiline(&mut s)
                        .interactive(false)
                        .desired_width(f32::INFINITY)
                        .desired_rows(18),
                );
                ui.horizontal(|ui| {
                    if ui.button("Copy diff").clicked() {
                        self.copy_text(ctx, diff);
                        self.show_diff = false;
                    }
                    if ui.button("Close").clicked() {
                        self.show_diff = false;
                    }
                });
            });
        self.show_diff = open;
    }

    fn show_extract(&mut self, title: &str, items: Vec<String>) {
        self.extract_title = title.to_string();
        self.extract_items = items;
        self.show_extract = true;
        self.maybe_unlock("used_extract");
    }

    fn extract_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_extract;
        egui::Window::new(&self.extract_title)
            .open(&mut open)
            .default_size([460.0, 320.0])
            .show(ctx, |ui| {
                if self.extract_items.is_empty() {
                    ui.label("Nothing found.");
                    return;
                }
                ui.label(format!(
                    "{} found — click one to copy it",
                    self.extract_items.len()
                ));
                let all = self.extract_items.join("\n");
                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show_rows(ui, ROW_HEIGHT, self.extract_items.len(), |ui, range| {
                        for i in range {
                            let Some(item) = self.extract_items.get(i).cloned() else { continue };
                            if ui
                                .add_sized(
                                    [ui.available_width(), ROW_HEIGHT],
                                    egui::Button::new(item.clone()).frame(false),
                                )
                                .on_hover_text("Copy this item")
                                .clicked()
                            {
                                self.copy_text(ctx, item);
                            }
                        }
                    });
                ui.horizontal(|ui| {
                    if ui.button("Copy all").clicked() {
                        self.copy_text(ctx, all);
                        self.show_extract = false;
                    }
                    if ui.button("Close").clicked() {
                        self.show_extract = false;
                    }
                });
            });
        self.show_extract = open;
    }

    fn open_note_dialog(&mut self, id: u64) {
        self.note_target = Some(id);
        self.note_input = self
            .items
            .iter()
            .find(|i| i.id == id)
            .and_then(|i| i.note.clone())
            .unwrap_or_default();
        self.show_note_dialog = true;
    }

    fn note_dialog_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_note_dialog;
        let target = self.note_target;
        if !open {
            self.note_target = None;
            return;
        }
        egui::Window::new("Item note")
            .open(&mut open)
            .default_size([360.0, 180.0])
            .show(ctx, |ui| {
                ui.label("A private note attached to this item (shown in tooltips):");
                ui.add(
                    egui::TextEdit::multiline(&mut self.note_input)
                        .hint_text("note…")
                        .desired_width(f32::INFINITY)
                        .desired_rows(4),
                );
                ui.horizontal(|ui| {
                    if ui.button("Save").clicked() {
                        if let Some(id) = target {
                            if let Some(found) = self.items.iter_mut().find(|i| i.id == id) {
                                let note = self.note_input.trim().to_string();
                                found.note = if note.is_empty() { None } else { Some(note) };
                            }
                        }
                        self.save_items();
                        self.maybe_unlock("used_note");
                        self.status = Some("Note saved".into());
                        self.show_note_dialog = false;
                        self.note_target = None;
                    }
                    if ui.button("Clear").clicked() {
                        if let Some(id) = target {
                            if let Some(found) = self.items.iter_mut().find(|i| i.id == id) {
                                found.note = None;
                            }
                        }
                        self.save_items();
                        self.status = Some("Note removed".into());
                        self.show_note_dialog = false;
                        self.note_target = None;
                    }
                    if ui.button("Cancel").clicked() {
                        self.show_note_dialog = false;
                        self.note_target = None;
                    }
                });
            });
        self.show_note_dialog = open;
    }

    fn copy_image(&mut self, img: &StoredImage) -> bool {
        let Some(rgba) = image::load_from_memory(&img.png).ok().map(|im| im.to_rgba8()) else {
            return false;
        };
        let data = arboard::ImageData {
            width: rgba.width() as usize,
            height: rgba.height() as usize,
            bytes: Cow::Owned(rgba.into_raw()),
        };
        self.clipboard.set_image(data).is_ok()
    }

    fn copy_text(&mut self, ctx: &egui::Context, text: String) {
        if self.clipboard.set_text(text.clone()).is_ok() {
            self.last_text = Some(text);
            self.status = Some("Copied to clipboard".into());
            if self.settings.auto_paste {
                ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true));
                self.pending_paste = Some(Instant::now() + Duration::from_millis(250));
            }
        }
    }

    fn copy_selected(&mut self, ctx: &egui::Context) {
        if let Some(i) = self.selected {
            self.copy_item(ctx, i);
        }
    }

    fn delete_selected(&mut self) {
        let mut ids: Vec<u64> = self.multi.iter().copied().collect();
        if let Some(i) = self.selected {
            if let Some(item) = self.filtered().get(i) {
                ids.push(item.id);
            }
        }
        ids.sort_unstable();
        ids.dedup();
        if ids.is_empty() {
            return;
        }
        let deleted: Vec<Item> = self.items.iter().filter(|i| ids.contains(&i.id)).cloned().collect();
        self.items.retain(|i| !ids.contains(&i.id));
        self.multi.clear();
        self.selected = None;
        self.thumbs.retain(|id, _| !ids.contains(id));
        self.last_deleted = deleted;
        self.trash.extend(self.last_deleted.iter().cloned());
        self.trash.truncate(100);
        self.save_items();
        self.save_trash();
        self.status = Some(format!(
            "{} item{} moved to trash (Ctrl+Z to undo)",
            self.last_deleted.len(),
            if self.last_deleted.len() == 1 { "" } else { "s" }
        ));
    }

    fn toggle_pin(&mut self) {
        let items = self.filtered();
        if let Some(i) = self.selected {
            if let Some(item) = items.get(i) {
                if let Some(found) = self.items.iter_mut().find(|x| x.id == item.id) {
                    found.pinned = !found.pinned;
                    self.save_items();
                }
            }
        }
    }

    fn transform_selected(&mut self, ctx: &egui::Context, action: &str) {
        let items = self.filtered();
        let Some(i) = self.selected else { return };
        let Some(item) = items.get(i) else { return };
        let Some(text) = &item.text else { return };
        let out = match action {
            "uppercase" => text.to_uppercase(),
            "lowercase" => text.to_lowercase(),
            "trim" => text.trim().to_string(),
            "urlencode" => urlencode(text),
            "stripnewlines" => text.replace('\n', " "),
            "cyclecase" => {
                if text.is_empty() {
                    text.clone()
                } else if text == &text.to_uppercase() {
                    text.split_whitespace()
                        .map(|w| {
                            let mut c = w.chars();
                            match c.next() {
                                Some(f) => f.to_uppercase().collect::<String>() + &c.as_str().to_lowercase(),
                                None => String::new(),
                            }
                        })
                        .collect::<Vec<_>>()
                        .join(" ")
                } else if text
                    .split_whitespace()
                    .all(|w| w.chars().next().map(|c| c.is_uppercase()).unwrap_or(false))
                    && text != &text.to_lowercase()
                {
                    text.to_lowercase()
                } else {
                    text.to_uppercase()
                }
            }
            _ => text.clone(),
        };
        self.add_text(out.clone(), None);
        self.copy_text(ctx, out);
    }

    // ---------- Tools (Batch D) ----------

    fn parse_color(text: &str) -> Option<(f64, f64, f64)> {
        let t = text.trim();
        if let Some(hex) = t.strip_prefix('#') {
            let h = hex.trim();
            let (r, g, b) = match h.len() {
                3 => (h[0..1].repeat(2), h[1..2].repeat(2), h[2..3].repeat(2)),
                6 => (h[0..2].to_string(), h[2..4].to_string(), h[4..6].to_string()),
                8 => (h[0..2].to_string(), h[2..4].to_string(), h[4..6].to_string()),
                _ => return None,
            };
            let p = |s: &str| u8::from_str_radix(s, 16).ok();
            return Some((p(&r)? as f64 / 255.0, p(&g)? as f64 / 255.0, p(&b)? as f64 / 255.0));
        }
        if t.starts_with("rgb(") && t.ends_with(')') {
            let inner = t[4..t.len() - 1].trim();
            let parts: Vec<&str> = inner.split(',').map(|s| s.trim()).collect();
            if parts.len() == 3 {
                let mut vals = Vec::new();
                for p in &parts {
                    let v = if let Some(pct) = p.strip_suffix('%') {
                        pct.trim().parse::<f64>().ok()? / 100.0
                    } else {
                        p.parse::<f64>().ok()? / 255.0
                    };
                    vals.push(v.clamp(0.0, 1.0));
                }
                return Some((vals[0], vals[1], vals[2]));
            }
        }
        None
    }

    fn rgb_to_hsl(r: f64, g: f64, b: f64) -> (f64, f64, f64) {
        let max = r.max(g).max(b);
        let min = r.min(g).min(b);
        let l = (max + min) / 2.0;
        if (max - min).abs() < 1e-9 {
            return (0.0, 0.0, l);
        }
        let d = max - min;
        let s = if l > 0.5 { d / (2.0 - max - min) } else { d / (max + min) };
        let h = if (max - r).abs() < 1e-9 {
            (g - b) / d + if g < b { 6.0 } else { 0.0 }
        } else if (max - g).abs() < 1e-9 {
            (b - r) / d + 2.0
        } else {
            (r - g) / d + 4.0
        };
        (h * 60.0, s, l)
    }

    fn rgb_to_cmyk(r: f64, g: f64, b: f64) -> (f64, f64, f64, f64) {
        let k = 1.0 - r.max(g).max(b);
        if k >= 1.0 - 1e-9 {
            return (0.0, 0.0, 0.0, 1.0);
        }
        let c = (1.0 - r - k) / (1.0 - k);
        let m = (1.0 - g - k) / (1.0 - k);
        let y = (1.0 - b - k) / (1.0 - k);
        (c, m, y, k)
    }

    fn color_formats(r: f64, g: f64, b: f64) -> (String, String, String) {
        let (h, s, l) = Self::rgb_to_hsl(r, g, b);
        let (c, m, y, k) = Self::rgb_to_cmyk(r, g, b);
        (
            format!(
                "rgb({}, {}, {})",
                (r * 255.0).round() as u32,
                (g * 255.0).round() as u32,
                (b * 255.0).round() as u32
            ),
            format!("hsl({:.0}, {:.0}%, {:.0}%)", h, s * 100.0, l * 100.0),
            format!(
                "cmyk({:.0}%, {:.0}%, {:.0}%, {:.0}%)",
                c * 100.0,
                m * 100.0,
                y * 100.0,
                k * 100.0
            ),
        )
    }

    fn is_valid_json(text: &str) -> bool {
        serde_json::from_str::<serde_json::Value>(text.trim()).is_ok()
    }

    fn json_pretty(text: &str) -> Option<String> {
        serde_json::from_str::<serde_json::Value>(text.trim())
            .ok()
            .and_then(|v| serde_json::to_string_pretty(&v).ok())
    }

    fn json_minify(text: &str) -> Option<String> {
        serde_json::from_str::<serde_json::Value>(text.trim())
            .ok()
            .and_then(|v| serde_json::to_string(&v).ok())
    }

    fn valid_base64(text: &str) -> bool {
        Self::base64_decode(text).is_some()
    }

    fn base64_decode(text: &str) -> Option<String> {
        use base64::Engine;
        let cleaned: String = text.trim().chars().filter(|c| !c.is_whitespace()).collect();
        let bytes = base64::engine::general_purpose::STANDARD.decode(&cleaned).ok()?;
        String::from_utf8(bytes).ok()
    }

    fn base64_encode(text: &str) -> String {
        use base64::Engine;
        base64::engine::general_purpose::STANDARD.encode(text.as_bytes())
    }

    fn hash_hex(text: &str, algo: &str) -> String {
        use sha2::Digest;
        match algo {
            "md5" => {
                let mut h = md5::Md5::new();
                h.update(text.as_bytes());
                format!("{:x}", h.finalize())
            }
            "sha1" => {
                let mut h = sha1::Sha1::new();
                h.update(text.as_bytes());
                format!("{:x}", h.finalize())
            }
            _ => {
                let mut h = sha2::Sha256::new();
                h.update(text.as_bytes());
                format!("{:x}", h.finalize())
            }
        }
    }

    fn math_eval(text: &str) -> Option<f64> {
        let expr = text.trim();
        if expr.is_empty() {
            return None;
        }
        meval::eval_str(expr).ok()
    }

    fn format_number(v: f64) -> String {
        let s = format!("{:.10}", v);
        let s = s.trim_end_matches('0').trim_end_matches('.');
        if s.is_empty() { "0".into() } else { s.to_string() }
    }

    fn counts_string(text: &str) -> String {
        let words = text.split_whitespace().count();
        let chars = text.chars().count();
        let lines = text.lines().count();
        format!("Words: {}\nCharacters: {}\nLines: {}", words, chars, lines)
    }

    // ---------- Batch E helpers ----------

    fn file_target(text: &str) -> Option<String> {
        let mut t = text.trim();
        if let Some(rest) = t.strip_prefix("file://") {
            t = rest.strip_prefix('/').unwrap_or(rest);
        }
        let t = t.trim_matches(['"', '\'']).trim_end_matches(|c: char| c.is_ascii_punctuation());
        if std::path::Path::new(t).exists() {
            Some(t.to_string())
        } else {
            None
        }
    }

    fn email_address(text: &str) -> Option<String> {
        let t = text.trim();
        if let Some(rest) = t.strip_prefix("mailto:") {
            let addr = rest.trim_matches(['"', '\'']);
            if addr.contains('@') && !addr.contains(' ') {
                return Some(addr.to_string());
            }
        }
        let re = EMAIL_RE
            .get_or_init(|| Regex::new(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$").expect("email regex"));
        if re.is_match(t) {
            Some(t.to_string())
        } else {
            None
        }
    }

    fn parse_date_str(text: &str) -> Option<i64> {
        let t = text.trim().trim_matches(['"', '\'']);
        if !t.is_empty() && t.bytes().all(|b| b.is_ascii_digit()) {
            if let Ok(n) = t.parse::<u64>() {
                match t.len() {
                    9..=11 => return Some(n as i64),
                    13 => return Some((n / 1000) as i64),
                    _ => {}
                }
            }
        }
        if let Ok(dt) = chrono::DateTime::parse_from_rfc3339(t) {
            return Some(dt.timestamp());
        }
        const DT_FMTS: [&str; 6] = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y/%m/%d %H:%M",
            "%m/%d/%Y %H:%M",
            "%d.%m.%Y %H:%M",
            "%d-%m-%Y %H:%M",
        ];
        for f in DT_FMTS {
            if let Ok(ndt) = chrono::NaiveDateTime::parse_from_str(t, f) {
                return Some(ndt.and_utc().timestamp());
            }
        }
        const D_FMTS: [&str; 9] = [
            "%Y-%m-%d",
            "%Y/%m/%d",
            "%m/%d/%Y",
            "%d.%m.%Y",
            "%d-%m-%Y",
            "%m-%d-%Y",
            "%Y%m%d",
            "%b %d %Y",
            "%d %b %Y",
        ];
        for f in D_FMTS {
            if let Ok(nd) = chrono::NaiveDate::parse_from_str(t, f) {
                return Some(nd.and_hms_opt(0, 0, 0).unwrap().and_utc().timestamp());
            }
        }
        None
    }

    fn parse_measure(text: &str) -> Option<(f64, &'static str)> {
        let t = text.trim();
        let num_end = t
            .find(|c: char| !(c.is_ascii_digit() || c == '.' || c == ',' || c == '-' || c == '+'))
            .unwrap_or(t.len());
        let (ns, us) = t.split_at(num_end);
        let n: f64 = ns.trim().replace(',', "").parse().ok()?;
        let u = us.trim().trim_end_matches('.').replace('°', "").to_lowercase();
        let key = match u.as_str() {
            "km" | "kilometer" | "kilometre" | "kilometers" | "kilometres" => "km",
            "m" | "meter" | "metre" | "meters" | "metres" => "m",
            "cm" | "centimeter" | "centimetre" | "centimeters" | "centimetres" => "cm",
            "mm" | "millimeter" | "millimetre" | "millimeters" | "millimetres" => "mm",
            "mi" | "mile" | "miles" => "mi",
            "ft" | "foot" | "feet" => "ft",
            "in" | "inch" | "inches" | "\"" => "in",
            "kg" | "kilogram" | "kilograms" | "kilo" | "kilos" => "kg",
            "g" | "gram" | "grams" => "g",
            "lb" | "lbs" | "pound" | "pounds" => "lb",
            "oz" | "ounce" | "ounces" => "oz",
            "c" | "celsius" | "centigrade" => "c",
            "f" | "fahrenheit" => "f",
            "k" | "kelvin" => "k",
            "gb" | "gigabyte" | "gigabytes" => "gb",
            "mb" | "megabyte" | "megabytes" => "mb",
            "kb" | "kilobyte" | "kilobytes" => "kb",
            "b" | "byte" | "bytes" => "b",
            "s" | "sec" | "secs" | "second" | "seconds" => "s",
            "min" | "mins" | "minute" | "minutes" => "min",
            "h" | "hr" | "hrs" | "hour" | "hours" => "h",
            "d" | "day" | "days" => "d",
            _ => return None,
        };
        Some((n, key))
    }

    fn convert_measure(v: f64, from: &str) -> Vec<(String, f64)> {
        let mut out: Vec<(String, f64)> = Vec::new();
        match from {
            "km" | "m" | "cm" | "mm" | "mi" | "ft" | "in" => {
                let meters: f64 = match from {
                    "km" => v * 1000.0,
                    "m" => v,
                    "cm" => v / 100.0,
                    "mm" => v / 1000.0,
                    "mi" => v * 1609.344,
                    "ft" => v * 0.3048,
                    _ => v * 0.0254,
                };
                for (label, f) in [
                    ("km", meters / 1000.0),
                    ("m", meters),
                    ("cm", meters * 100.0),
                    ("mm", meters * 1000.0),
                    ("mi", meters / 1609.344),
                    ("ft", meters / 0.3048),
                    ("in", meters / 0.0254),
                ] {
                    out.push((label.to_string(), f));
                }
            }
            "kg" | "g" | "lb" | "oz" => {
                let kg: f64 = match from {
                    "kg" => v,
                    "g" => v / 1000.0,
                    "lb" => v * 0.45359237,
                    _ => v * 0.028349523125,
                };
                for (label, f) in [
                    ("kg", kg),
                    ("g", kg * 1000.0),
                    ("lb", kg / 0.45359237),
                    ("oz", kg / 0.028349523125),
                ] {
                    out.push((label.to_string(), f));
                }
            }
            "c" | "f" | "k" => {
                let celsius: f64 = match from {
                    "c" => v,
                    "f" => (v - 32.0) * 5.0 / 9.0,
                    _ => v - 273.15,
                };
                out.push(("c".into(), celsius));
                out.push(("f".into(), celsius * 9.0 / 5.0 + 32.0));
                out.push(("k".into(), celsius + 273.15));
            }
            "gb" | "mb" | "kb" | "b" => {
                let bytes: f64 = match from {
                    "gb" => v * 1073741824.0,
                    "mb" => v * 1048576.0,
                    "kb" => v * 1024.0,
                    _ => v,
                };
                for (label, f) in [
                    ("GB", bytes / 1073741824.0),
                    ("MB", bytes / 1048576.0),
                    ("KB", bytes / 1024.0),
                    ("B", bytes),
                ] {
                    out.push((label.to_string(), f));
                }
            }
            "s" | "min" | "h" | "d" => {
                let secs: f64 = match from {
                    "s" => v,
                    "min" => v * 60.0,
                    "h" => v * 3600.0,
                    _ => v * 86400.0,
                };
                for (label, f) in [
                    ("s", secs),
                    ("min", secs / 60.0),
                    ("h", secs / 3600.0),
                    ("d", secs / 86400.0),
                ] {
                    out.push((label.to_string(), f));
                }
            }
            _ => {}
        }
        out
    }

    fn parse_int(text: &str) -> Option<i128> {
        let t = text.trim().replace(',', "");
        if t.is_empty() {
            return None;
        }
        t.parse::<i128>().ok()
    }

    fn parse_float(text: &str) -> Option<f64> {
        let t = text.trim().replace(',', "");
        if t.is_empty() {
            return None;
        }
        t.parse::<f64>().ok()
    }

    fn ordinal(n: i128) -> String {
        let s = n.abs().to_string();
        let suffix = if s.len() >= 2 && (s.ends_with("11") || s.ends_with("12") || s.ends_with("13")) {
            "th"
        } else {
            match s.chars().last() {
                Some('1') => "st",
                Some('2') => "nd",
                Some('3') => "rd",
                _ => "th",
            }
        };
        format!("{}{}", s, suffix)
    }

    fn thousands(n: i128) -> String {
        let neg = n < 0;
        let s = n.abs().to_string();
        let mut out = String::new();
        for (i, c) in s.chars().enumerate() {
            if i > 0 && (s.len() - i) % 3 == 0 {
                out.push(',');
            }
            out.push(c);
        }
        if neg {
            format!("-{}", out)
        } else {
            out
        }
    }

    fn thousands_f(v: f64) -> String {
        let s = format!("{:.2}", v);
        let (ip, fp) = s.split_once('.').unwrap_or((&s, ""));
        let neg = ip.starts_with('-');
        let digits = ip.trim_start_matches('-');
        let mut out = String::new();
        for (i, c) in digits.chars().enumerate() {
            if i > 0 && (digits.len() - i) % 3 == 0 {
                out.push(',');
            }
            out.push(c);
        }
        format!("{}{}.{}", if neg { "-" } else { "" }, out, fp)
    }

    fn roman(n: i128) -> Option<String> {
        if !(1..=3999).contains(&n) {
            return None;
        }
        let table: [(i128, &str); 13] = [
            (1000, "M"),
            (900, "CM"),
            (500, "D"),
            (400, "CD"),
            (100, "C"),
            (90, "XC"),
            (50, "L"),
            (40, "XL"),
            (10, "X"),
            (9, "IX"),
            (5, "V"),
            (4, "IV"),
            (1, "I"),
        ];
        let mut m = n;
        let mut out = String::new();
        for (val, sym) in table {
            while m >= val {
                out.push_str(sym);
                m -= val;
            }
        }
        Some(out)
    }

    fn redact_cards(text: &str) -> String {
        let re = CARD_RE.get_or_init(|| {
            Regex::new(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{3,4}\b").expect("card regex")
        });
        re.replace_all(text, |caps: &regex::Captures| {
            let digits: String = caps[0].chars().filter(|c| c.is_ascii_digit()).collect();
            let last4 = &digits[digits.len().saturating_sub(4)..];
            format!("•••• •••• •••• {}", last4)
        })
        .to_string()
    }

    fn tag_item(&mut self, id: u64, tag: &str) {
        let tag = tag.trim();
        if tag.is_empty() {
            return;
        }
        if let Some(found) = self.items.iter_mut().find(|i| i.id == id) {
            if !found.tags.iter().any(|t| t.eq_ignore_ascii_case(tag)) {
                found.tags.push(tag.to_string());
            }
        }
    }

    fn remove_tag(&mut self, id: u64, tag: &str) {
        if let Some(found) = self.items.iter_mut().find(|i| i.id == id) {
            found.tags.retain(|t| t != tag);
        }
    }

    fn tag_dialog_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_tag_dialog;
        let target = self.tag_target;
        if !open {
            self.tag_target = None;
            return;
        }
        egui::Window::new("Add tag")
            .open(&mut open)
            .default_size([320.0, 120.0])
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let label = ui.label("Tag:");
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.tag_input)
                            .id(egui::Id::new("tag_input"))
                            .hint_text("e.g. work"),
                    );
                    resp.labelled_by(label.id);
                });
                let mut all_tags: Vec<String> = Vec::new();
                for item in &self.items {
                    for t in &item.tags {
                        if !all_tags.contains(t) {
                            all_tags.push(t.clone());
                        }
                    }
                }
                if !all_tags.is_empty() {
                    ui.horizontal_wrapped(|ui| {
                        ui.label("Existing:");
                        let mut pick: Option<String> = None;
                        for t in &all_tags {
                            if ui.small_button(t).clicked() {
                                pick = Some(t.clone());
                            }
                        }
                        if let Some(p) = pick {
                            self.tag_input = p;
                        }
                    });
                }
                ui.horizontal(|ui| {
                    if ui.button("Apply").clicked() {
                        let tag = self.tag_input.clone();
                        if let Some(id) = target {
                            self.tag_item(id, &tag);
                            self.save_items();
                            self.maybe_unlock("used_tags");
                            self.status = Some(if tag.trim().is_empty() {
                                "No tag entered".into()
                            } else {
                                format!("Tagged with '{}'", tag.trim())
                            });
                        }
                        self.show_tag_dialog = false;
                        self.tag_target = None;
                        self.tag_input.clear();
                    }
                    if ui.button("Cancel").clicked() {
                        self.show_tag_dialog = false;
                        self.tag_target = None;
                        self.tag_input.clear();
                    }
                });
            });
        if !open {
            self.show_tag_dialog = false;
            self.tag_target = None;
        }
    }

    fn trash_ui(&mut self, ctx: &egui::Context) {
        let mut open = self.show_trash;
        egui::Window::new("Trash")
            .open(&mut open)
            .default_size([460.0, 320.0])
            .show(ctx, |ui| {
                if self.trash.is_empty() {
                    ui.label(egui::RichText::new("Trash is empty").weak());
                    return;
                }
                ui.horizontal(|ui| {
                    ui.label(format!("{} item{} in trash", self.trash.len(), if self.trash.len() == 1 { "" } else { "s" }));
                    if ui.small_button("Restore all").clicked() {
                        let mut items = std::mem::take(&mut self.trash);
                        items.reverse();
                        for item in items {
                            if !self.items.iter().any(|i| i.id == item.id) {
                                self.items.insert(0, item);
                            }
                        }
                        self.save_items();
                        self.save_trash();
                        self.status = Some("All items restored".into());
                    }
                    if ui.small_button("Empty trash").on_hover_text("Permanently delete all trashed items").clicked() {
                        self.empty_trash();
                    }
                });
                ui.add_space(4.0);
                egui::ScrollArea::vertical().auto_shrink([false, false]).show_rows(
                    ui,
                    ROW_HEIGHT,
                    self.trash.len(),
                    |ui, range| {
                        for i in range {
                            let Some(item) = self.trash.get(i).cloned() else { continue };
                            let preview = Self::preview(&item);
                            ui.horizontal(|ui| {
                                if ui.small_button("Restore").clicked() {
                                    self.restore_item(item.id);
                                }
                                ui.label(egui::RichText::new(preview).weak());
                            });
                        }
                    },
                );
            });
        if !open {
            self.show_trash = false;
        }
    }

    fn toggle_window(&mut self, ctx: &egui::Context) {
        if !self.window_visible {
            if let Some(enigo) = &self.enigo {
                if let Ok((x, y)) = enigo.location() {
                    ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(egui::pos2(
                        x as f32 - 260.0,
                        y as f32 - 40.0,
                    )));
                }
            }
        }
        self.window_visible = !self.window_visible;
        if !self.window_visible && self.settings.lock_on_hide && !self.locked {
            self.locked = true;
            self.pin_input.clear();
            self.status = Some("Locked — recording paused".into());
        }
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(self.window_visible));
        if self.window_visible {
            ctx.memory_mut(|m| m.request_focus(egui::Id::new("search")));
        }
    }

    fn queue_push(&mut self) {
        if let Ok(text) = self.clipboard.get_text() {
            if !text.is_empty() {
                self.queue.push(text);
                self.maybe_unlock("used_queue");
                self.status = Some(format!(
                    "Queued for paste ({} in queue) — paste with {}",
                    self.queue.len(),
                    PASTE_HOTKEY
                ));
            }
        }
    }

    fn queue_paste_next(&mut self, ctx: &egui::Context) {
        if self.queue.is_empty() {
            self.status = Some(format!(
                "Queue empty — queue items with {} first",
                QUEUE_HOTKEY
            ));
            return;
        }
        let text = self.queue.remove(0);
        let _ = self.clipboard.set_text(text.clone());
        self.last_text = Some(text);
        if self.window_visible {
            ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true));
        }
        self.pending_paste = Some(Instant::now() + Duration::from_millis(250));
        self.status = Some(format!(
            "Pasted — {} item(s) left in queue",
            self.queue.len()
        ));
    }

    fn kill_switch(&mut self, ctx: &egui::Context) {
        self.items.clear();
        self.selected = None;
        self.multi.clear();
        self.thumbs.clear();
        self.queue.clear();
        let _ = self.clipboard.clear();
        self.last_text = None;
        self.last_image = None;
        self.save_items();
        if self.window_visible {
            self.window_visible = false;
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        }
        self.status = Some("Kill switch: history, queue and clipboard cleared".into());
    }

    fn toggle_pause(&mut self) {
        self.settings.paused = !self.settings.paused;
        self.save_settings();
        self.status = Some(if self.settings.paused {
            "Recording paused".into()
        } else {
            "Recording resumed".into()
        });
    }

    fn apply_theme(&self, ctx: &egui::Context) {
        let dark = if self.settings.system_theme {
            ctx.system_theme().map(|t| t == egui::Theme::Dark).unwrap_or(false)
        } else {
            self.settings.dark
        };
        if dark {
            ctx.set_visuals(egui::Visuals::dark());
        } else {
            ctx.set_visuals(egui::Visuals::light());
        }
        if let Some([r, g, b]) = self.settings.accent {
            let col = egui::Color32::from_rgb(r, g, b);
            ctx.all_styles_mut(|style| {
                style.visuals.selection.bg_fill = col;
                style.visuals.selection.stroke = egui::Stroke::new(1.0_f32, col);
                style.visuals.hyperlink_color = col;
                style.visuals.widgets.inactive.bg_stroke = egui::Stroke::new(1.0_f32, col);
                style.visuals.widgets.hovered.bg_stroke = egui::Stroke::new(2.0_f32, col);
                style.visuals.widgets.active.bg_stroke = egui::Stroke::new(2.0_f32, col);
            });
        }
        let scale = if self.settings.large_print {
            self.settings.font_scale * 1.35
        } else {
            self.settings.font_scale
        };
        ctx.set_pixels_per_point(scale);
    }

    fn rel_time(now: u64, t: u64) -> String {
        if t == 0 {
            return String::new();
        }
        let d = now.saturating_sub(t);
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

    fn item_day(t: u64) -> Option<(i32, u32, u32)> {
        chrono::DateTime::from_timestamp(t as i64, 0).map(|dt| {
            let d = dt.with_timezone(&chrono::Local).date_naive();
            (d.year(), d.month(), d.day())
        })
    }

    fn day_label(t: u64) -> String {
        let Some(dt) = chrono::DateTime::from_timestamp(t as i64, 0) else {
            return String::new();
        };
        let local = dt.with_timezone(&chrono::Local);
        let d = local.date_naive();
        let today = chrono::Local::now().date_naive();
        if d == today {
            "Today".into()
        } else if d == today.pred_opt().unwrap_or(d) {
            "Yesterday".into()
        } else if d.year() == today.year() {
            format!("{} {} {}", local.format("%a"), d.day(), local.format("%b"))
        } else {
            format!("{} {} {}", local.format("%a"), d.day(), local.format("%b %Y"))
        }
    }

    fn preview(item: &Item) -> String {
        let now = Self::now();
        let mut out = String::new();
        if item.pinned {
            out.push_str("[P] ");
        }
        if item.burn {
            out.push_str("[BURN] ");
        }
        if let Some(app) = &item.app {
            let app: String = app.chars().take(18).collect();
            if !app.is_empty() {
                out.push_str("[");
                out.push_str(&app);
                out.push_str("] ");
            }
        }
        if let Some(text) = &item.text {
            let time = Self::rel_time(now, item.time);
            if !time.is_empty() {
                out.push_str(&time);
                out.push_str(" · ");
            }
            if find_url(text).is_some() {
                out.push_str("🔗 ");
            }
            let one_line: String = text.replace('\n', " ");
            let clipped: String = one_line.chars().take(PREVIEW_LEN).collect();
            out.push_str(&clipped);
            if one_line.chars().count() > PREVIEW_LEN {
                out.push_str("...");
            }
        } else if let Some(img) = &item.image {
            let time = Self::rel_time(now, item.time);
            if !time.is_empty() {
                out.push_str(&time);
                out.push_str(" · ");
            }
            out.push_str(&format!("[IMG] {}x{} ({} KB)", img.w, img.h, img.png.len() / 1024));
        } else if !item.files.is_empty() {
            let time = Self::rel_time(now, item.time);
            if !time.is_empty() {
                out.push_str(&time);
                out.push_str(" · ");
            }
            let first = item.files[0].rsplit(['\\', '/']).next().unwrap_or(&item.files[0]);
            let first: String = first.chars().take(60).collect();
            if item.files.len() == 1 {
                out.push_str(&format!("📄 {}", first));
            } else {
                out.push_str(&format!("📁 {} files · {}", item.files.len(), first));
            }
        }
        out
    }

    fn item_tooltip(item: &Item) -> String {
        let mut tip = String::new();
        let full = chrono::DateTime::from_timestamp(item.time as i64, 0)
            .map(|d| d.with_timezone(&chrono::Local).format("%Y-%m-%d %H:%M:%S").to_string())
            .unwrap_or_default();
        if !full.is_empty() {
            tip.push_str(&format!("Captured: {}\n", full));
        }
        if let Some(app) = &item.app {
            if !app.is_empty() {
                tip.push_str(&format!("From: {}\n", app));
            }
        }
        if item.copies > 0 {
            tip.push_str(&format!("Copied {} time(s)\n", item.copies));
        }
        if !item.tags.is_empty() {
            tip.push_str(&format!("Tags: {}\n", item.tags.join(", ")));
        }
        if let Some(note) = &item.note {
            if !note.is_empty() {
                tip.push_str(&format!("Note: {}\n", note.replace('\n', " ")));
            }
        }
        if !item.files.is_empty() {
            tip.push_str("Files:\n");
            for f in item.files.iter().take(8) {
                tip.push_str(&format!("  {}\n", f));
            }
        }
        tip.push_str(
            &item
                .text
                .as_deref()
                .map(|t| t.chars().take(800).collect::<String>())
                .or_else(|| {
                    item.image.as_ref().map(|img| {
                        format!("[image] {}x{} ({} KB)", img.w, img.h, img.png.len() / 1024)
                    })
                })
                .unwrap_or_default(),
        );
        tip
    }

    fn thumb(&mut self, ctx: &egui::Context, item: &Item) -> Option<egui::TextureHandle> {
        let img = item.image.as_ref()?;
        if let Some(tex) = self.thumbs.get(&item.id) {
            return Some(tex.clone());
        }
        if self.thumbs.len() > 600 {
            self.thumbs.clear();
        }
        let rgba = image::load_from_memory(&img.png).ok()?.to_rgba8();
        let color = egui::ColorImage::from_rgba_unmultiplied(
            [rgba.width() as usize, rgba.height() as usize],
            &rgba,
        );
        let tex = ctx.load_texture(
            format!("img-{}", item.id),
            color,
            egui::TextureOptions::LINEAR,
        );
        self.thumbs.insert(item.id, tex.clone());
        Some(tex)
    }

    fn speak_selected(&mut self) {
        let items = self.filtered();
        let Some(i) = self.selected else { return };
        let Some(item) = items.get(i) else { return };
        if let Some(text) = &item.text {
            speak_text(text);
            self.maybe_unlock("used_tts");
        }
    }

    fn export_history(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("JSON", &["json"])
            .set_file_name("clipboard_history_export.json")
            .save_file()
        {
            let _ = fs::write(&path, serde_json::to_vec_pretty(&self.items).unwrap_or_default());
            self.status = Some("History exported".into());
        }
    }

    fn export_history_markdown(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("Markdown", &["md"])
            .set_file_name("clipboard_history.md")
            .save_file()
        {
            let mut out = String::from("# Clipboard History\n\n");
            out.push_str(&format!("Exported on {}\n\n", chrono::Local::now().format("%Y-%m-%d %H:%M:%S")));
            for (i, item) in self.items.iter().enumerate() {
                let when = chrono::DateTime::from_timestamp(item.time as i64, 0)
                    .map(|d| d.with_timezone(&chrono::Local).format("%Y-%m-%d %H:%M").to_string())
                    .unwrap_or_default();
                let mut tags = String::new();
                if !item.tags.is_empty() {
                    tags = format!(" | `{}`", item.tags.join("`, `"));
                }
                if let Some(text) = &item.text {
                    out.push_str(&format!("### {}. {} ({}){}\n\n", i + 1, when, if item.pinned { "pinned" } else { "" }, tags));
                    out.push_str("```\n");
                    out.push_str(&text.replace("```", "\\`\\`\\`"));
                    out.push('\n');
                    out.push_str("```\n\n");
                } else if let Some(img) = &item.image {
                    out.push_str(&format!("### {}. {} — image {}x{} ({} KB){}\n\n", i + 1, when, img.w, img.h, img.png.len() / 1024, tags));
                }
            }
            let _ = fs::write(&path, out);
            self.status = Some("History exported as Markdown".into());
        }
    }

    fn export_history_html(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("HTML", &["html"])
            .set_file_name("clipboard_history.html")
            .save_file()
        {
            let mut out = String::from("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">");
            out.push_str("<title>Clipboard History</title></head><body>");
            out.push_str("<h1>Clipboard History</h1>");
            out.push_str(&format!(
                "<p>Exported on {}</p>",
                chrono::Local::now().format("%Y-%m-%d %H:%M:%S")
            ));
            out.push_str("<ul>");
            for item in &self.items {
                let when = chrono::DateTime::from_timestamp(item.time as i64, 0)
                    .map(|d| d.with_timezone(&chrono::Local).format("%Y-%m-%d %H:%M").to_string())
                    .unwrap_or_default();
                let esc = |s: &str| s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;");
                if let Some(text) = &item.text {
                    out.push_str(&format!(
                        "<li><b>{}</b>{}<pre>{}</pre></li>",
                        when,
                        if item.pinned { " (pinned)" } else { "" },
                        esc(text)
                    ));
                } else if let Some(img) = &item.image {
                    out.push_str(&format!(
                        "<li><b>{}</b> — image {}x{} ({} KB)</li>",
                        when,
                        img.w,
                        img.h,
                        img.png.len() / 1024
                    ));
                }
            }
            out.push_str("</ul></body></html>");
            let _ = fs::write(&path, out);
            self.status = Some("History exported as HTML".into());
        }
    }

    fn import_history(&mut self) {
        if let Some(path) = rfd::FileDialog::new().add_filter("JSON", &["json"]).pick_file() {
            let imported: Vec<Item> = fs::read(&path)
                .ok()
                .and_then(|raw| serde_json::from_slice(&raw).ok())
                .unwrap_or_default();
            let mut added = 0usize;
            for mut item in imported {
                let dup = item
                    .text
                    .as_ref()
                    .map(|t| self.items.iter().any(|i| i.text.as_deref() == Some(t.as_str())))
                    .unwrap_or_else(|| {
                        item.hash
                            .map(|h| self.items.iter().any(|i| i.hash == Some(h)))
                            .unwrap_or(false)
                    });
                if !dup {
                    item.id = self.next_id;
                    self.next_id += 1;
                    self.items.push(item);
                    added += 1;
                }
            }
            self.prune();
            self.save_items();
            self.status = Some(format!("Imported {} item(s)", added));
        }
    }

    fn export_bundle(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("Clipboard bundle", &["chb"])
            .set_file_name("clipboard_history_bundle.chb")
            .save_file()
        {
            let json = serde_json::to_vec(&self.items).unwrap_or_default();
            let out = match crypto_key() {
                Some(k) => {
                    let mut v = b"chb1enc:".to_vec();
                    v.extend(encrypt_bytes(&json, &k));
                    v
                }
                None => {
                    let mut v = b"chb1plain:".to_vec();
                    v.extend(json);
                    v
                }
            };
            if fs::write(&path, out).is_ok() {
                self.maybe_unlock("used_bundle");
                self.status = Some("Encrypted bundle exported (same device only — key is per-machine)".into());
            } else {
                self.status = Some("Bundle export failed".into());
            }
        }
    }

    fn import_bundle(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("Clipboard bundle", &["chb"])
            .pick_file()
        {
            let raw = match fs::read(&path) {
                Ok(r) => r,
                Err(_) => {
                    self.status = Some("Could not read bundle".into());
                    return;
                }
            };
            let plain = if raw.starts_with(b"chb1enc:") {
                crypto_key()
                    .and_then(|k| decrypt_bytes(&raw[8..], &k))
                    .unwrap_or_default()
            } else if raw.starts_with(b"chb1plain:") {
                raw[9..].to_vec()
            } else {
                raw
            };
            let imported: Vec<Item> = serde_json::from_slice(&plain).unwrap_or_default();
            let mut added = 0usize;
            for mut item in imported {
                let dup = item
                    .text
                    .as_ref()
                    .map(|t| self.items.iter().any(|i| i.text.as_deref() == Some(t.as_str())))
                    .unwrap_or_else(|| {
                        item.hash
                            .map(|h| self.items.iter().any(|i| i.hash == Some(h)))
                            .unwrap_or(false)
                    });
                if !dup {
                    item.id = self.next_id;
                    self.next_id += 1;
                    self.items.push(item);
                    added += 1;
                }
            }
            self.prune();
            self.save_items();
            self.maybe_unlock("used_bundle");
            self.status = Some(format!("Imported {} item(s) from bundle", added));
        }
    }

    fn lock_ui(&mut self, ctx: &egui::Context) {
        egui::CentralPanel::default().show(ctx, |ui| {
            ui.centered_and_justified(|ui| {
                egui::Frame::group(ui.style())
                    .inner_margin(24.0)
                    .show(ui, |ui| {
                        ui.set_width(300.0);
                        ui.heading("Clipboard History — locked");
                        ui.label("Recording is paused. Enter your PIN to unlock.");
                        ui.add_space(8.0);
                        let label = ui.label("PIN:");
                        let resp = ui.add(
                            egui::TextEdit::singleline(&mut self.pin_input)
                                .id(egui::Id::new("pin_input"))
                                .password(true)
                                .hint_text("PIN"),
                        );
                        resp.labelled_by(label.id);
                        ctx.memory_mut(|m| {
                            if m.focused() != Some(egui::Id::new("pin_input")) {
                                m.request_focus(egui::Id::new("pin_input"));
                            }
                        });
                        ui.add_space(8.0);
                        ui.horizontal(|ui| {
                            let pin = self.pin_input.clone();
                            if ui.button("Unlock").clicked() {
                                self.unlock(&pin);
                            }
                            if ui.button("Hide").clicked() {
                                self.window_visible = false;
                                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
                            }
                        });
                        let enter = ctx.input(|i| i.key_pressed(egui::Key::Enter));
                        if enter {
                            let pin = self.pin_input.clone();
                            self.unlock(&pin);
                        }
                    });
            });
        });
    }

    fn save_selected_as_snippet(&mut self) {
        let items = self.filtered();
        let Some(i) = self.selected else { return };
        let Some(item) = items.get(i) else { return };
        let Some(text) = &item.text else { return };
        let name: String = text.chars().take(30).collect();
        let name = if name.is_empty() { "snippet".into() } else { name };
        self.snippets.push(Snippet { name, text: text.clone() });
        self.save_snippets();
    }

    fn save_snippets(&self) {
        let path = self.resolved_dir().join("clipboard_snippets.json");
        Self::ensure_parent(&path);
        let _ = fs::write(&path, serde_json::to_vec(&self.snippets).unwrap_or_default());
        Self::sync_expander(&self.settings.expand_trigger, &self.snippets);
    }

    fn load_snippets(&mut self) {
        let path = self.resolved_dir().join("clipboard_snippets.json");
        self.snippets = fs::read(&path)
            .ok()
            .and_then(|raw| serde_json::from_slice(&raw).ok())
            .unwrap_or_default();
        Self::sync_expander(&self.settings.expand_trigger, &self.snippets);
    }

    // ---------- UI ----------

    fn header_ui(&mut self, ctx: &egui::Context, ui: &mut egui::Ui) {
        ui.add_space(4.0);
        ui.horizontal(|ui| {
            let label = ui.label("Search clipboard history:");
            let resp = ui.add_sized(
                [ui.available_width(), 22.0],
                egui::TextEdit::singleline(&mut self.filter)
                    .id(egui::Id::new("search"))
                    .hint_text("Filter (Ctrl+F)"),
            );
            resp.labelled_by(label.id);
        });
        if self.filter.trim().is_empty() && !self.recent_searches.is_empty() {
            ui.horizontal_wrapped(|ui| {
                ui.label("Recent searches:");
                let mut clear_recents = false;
                let mut pick: Option<String> = None;
                for r in &self.recent_searches {
                    if ui.small_button(r).on_hover_text("Restore this search").clicked() {
                        pick = Some(r.clone());
                    }
                }
                if ui.small_button("Clear recents").clicked() {
                    clear_recents = true;
                }
                if let Some(p) = pick {
                    self.filter = p;
                    self.status = Some("Search restored".into());
                }
                if clear_recents {
                    self.recent_searches.clear();
                }
            });
        }
        if !self.filter.trim().is_empty() {
            let q = self.filter.trim().to_lowercase();
            if let Some(snip) = self
                .snippets
                .iter()
                .find(|s| s.name.to_lowercase().starts_with(&q) && s.name.to_lowercase() != q)
            {
                let name = snip.name.clone();
                let text = snip.text.clone();
                ui.horizontal(|ui| {
                    ui.label("Snippet:");
                    if ui
                        .small_button(format!("{} — paste with Ctrl+Enter", name))
                        .on_hover_text("Copy this snippet to the clipboard")
                        .clicked()
                    {
                        self.copy_text(ctx, text);
                        self.status = Some("Snippet copied".into());
                    }
                });
            }
        }
        ui.horizontal(|ui| {
            ui.checkbox(&mut self.regex_on, "Regex");
            if ui.checkbox(&mut self.settings.fuzzy_search, "Fuzzy").on_hover_text(
                "Match words as subsequences (fzf-style): 'hlwr' finds 'hello world'",
            ).changed() {
                self.save_settings();
            }
            let current = focused_window_title().unwrap_or_default();
            let app_label = if self.app_filter {
                let short: String = current.chars().take(24).collect();
                if short.is_empty() {
                    "This app only".to_string()
                } else {
                    format!("From: {}", short)
                }
            } else {
                "From: All apps".to_string()
            };
            if ui
                .selectable_label(self.app_filter, app_label)
                .on_hover_text("Only show items copied while this window was focused")
                .clicked()
            {
                self.app_filter = !self.app_filter;
            }
            ui.separator();
            ui.label("Sort:");
            egui::ComboBox::from_id_salt("sort_mode")
                .selected_text(["Newest", "Oldest", "Most copied"][self.settings.sort_mode.min(2)])
                .show_ui(ui, |ui| {
                    for (i, name) in ["Newest", "Oldest", "Most copied"].iter().enumerate() {
                        if ui.selectable_label(self.settings.sort_mode == i, *name).clicked() {
                            self.settings.sort_mode = i;
                            self.save_settings();
                        }
                    }
                });
            let mut all_tags: Vec<String> = Vec::new();
            for item in &self.items {
                for t in &item.tags {
                    if !all_tags.contains(t) {
                        all_tags.push(t.clone());
                    }
                }
            }
            if !all_tags.is_empty() {
                ui.separator();
                ui.label("Tag:");
                egui::ComboBox::from_id_salt("tag_filter")
                    .selected_text(if self.tag_filter.is_empty() {
                        "All".to_string()
                    } else {
                        self.tag_filter.clone()
                    })
                    .show_ui(ui, |ui| {
                        if ui.selectable_label(self.tag_filter.is_empty(), "All").clicked() {
                            self.tag_filter.clear();
                        }
                        for t in &all_tags {
                            if ui.selectable_label(self.tag_filter == *t, t).clicked() {
                                self.tag_filter = t.clone();
                            }
                        }
                    });
            }
            ui.separator();
            if ui
                .selectable_label(self.show_grid, if self.show_grid { "Grid" } else { "List" })
                .on_hover_text("Toggle between list and image-grid view")
                .clicked()
            {
                self.show_grid = !self.show_grid;
                self.maybe_unlock("used_grid");
            }
            ui.separator();
            for (text, open) in [
                ("Settings", &mut self.show_settings),
                ("Snippets", &mut self.show_snippets),
                ("Emoji", &mut self.show_emoji),
                ("Stats", &mut self.show_stats),
            ] {
                if ui.button(text).clicked() {
                    *open = !*open;
                }
            }
        });
        ui.add_space(2.0);
        ui.horizontal(|ui| {
            ui.label(
                egui::RichText::new(format!(
                    "{} items ({} shown){}",
                    self.items.len(),
                    self.filtered().len(),
                    if self.settings.paused { " · PAUSED" } else { "" }
                ))
                .weak(),
            );
            if let Some(name) = self.filter.trim().strip_prefix("tag:") {
                let name = name.trim().to_string();
                if !name.is_empty() {
                    let n = self.filtered().len();
                    if ui
                        .small_button(format!("Tag {} shown as '{}'", n, name))
                        .on_hover_text("Applies this tag to every currently shown item")
                        .clicked()
                    {
                        for item in self.items.iter_mut() {
                            if !item.tags.iter().any(|t| t.eq_ignore_ascii_case(&name)) {
                                item.tags.push(name.clone());
                            }
                        }
                        self.save_items();
                        self.maybe_unlock("used_tags");
                        self.status = Some(format!("Tagged {} items with '{}'", n, name));
                    }
                }
            }
        });
        ui.add_space(4.0);
        let _ = ctx;
    }

    fn list_ui(&mut self, ctx: &egui::Context, ui: &mut egui::Ui, filtered: &[Item]) {
        if filtered.is_empty() {
            ui.add_space(12.0);
            ui.centered_and_justified(|ui| {
                ui.label(egui::RichText::new("Copy something — it will appear here").weak());
            });
            return;
        }
        egui::ScrollArea::vertical()
            .auto_shrink([false, false])
            .show_rows(ui, ROW_HEIGHT, filtered.len(), |ui, range| {
                for i in range {
                    let Some(item) = filtered.get(i) else { continue };
                    let selected = self.selected == Some(i);
                    let in_multi = self.multi.contains(&item.id);
                    let day_changed = i == 0
                        || filtered
                            .get(i - 1)
                            .and_then(|prev| Self::item_day(prev.time))
                            != Self::item_day(item.time);
                    let pinned_section = self.settings.smart_sections
                        && item.pinned
                        && (i == 0 || !filtered[i - 1].pinned);
                    let label = Self::preview(item);
                    let mut rich = egui::RichText::new(label);
                    if selected {
                        rich = rich.background_color(egui::Color32::from_gray(70));
                    }
                    if in_multi {
                        rich = rich.strong().color(egui::Color32::from_rgb(0, 190, 255));
                    }
                    if pinned_section {
                        ui.add_space(6.0);
                        ui.label(
                            egui::RichText::new("📌 Pinned")
                                .strong()
                                .color(ui.visuals().weak_text_color()),
                        );
                        ui.add_space(2.0);
                    }
                    let row = ui.horizontal(|ui| {
                        if day_changed && !pinned_section {
                            ui.add(
                                egui::Label::new(
                                    egui::RichText::new(Self::day_label(item.time))
                                        .strong()
                                        .color(ui.visuals().weak_text_color()),
                                )
                                .sense(egui::Sense::hover()),
                            );
                        }
                        if item.image.is_some() {
                            if let Some(tex) = self.thumb(ctx, item) {
                                ui.add(
                                    egui::Image::new(&tex)
                                        .fit_to_exact_size(egui::vec2(26.0, 26.0))
                                        .sense(egui::Sense::click()),
                                );
                            }
                        }
                        let tooltip = Self::item_tooltip(item);
                        let resp = ui.add_sized(
                            [ui.available_width(), ROW_HEIGHT],
                            egui::Label::new(rich).sense(egui::Sense::click()),
                        );
                        let resp = resp.on_hover_text(tooltip);
                        let ctrl_click = resp.clicked() && ctx.input(|i| i.modifiers.ctrl);
                        let _ = ctrl_click;
                        resp
                    });
                    let resp = row.inner;
                    if resp.clicked() && ctx.input(|i| i.modifiers.ctrl) {
                        if self.multi.contains(&item.id) {
                            self.multi.remove(&item.id);
                        } else {
                            self.multi.insert(item.id);
                        }
                    } else if resp.clicked() {
                        self.selected = Some(i);
                        self.multi.clear();
                        self.copy_item(ctx, i);
                    }
                    resp.context_menu(|ui| {
                        ui.set_min_width(180.0);
                        if ui.button("Copy").clicked() {
                            self.selected = Some(i);
                            self.copy_item(ctx, i);
                            ui.close_menu();
                        }
                        if let Some(text) = &item.text {
                            if let Some(url) = find_url(text) {
                                if ui.button("Open in browser").clicked() {
                                    open_url(&url);
                                    ui.close_menu();
                                }
                                if ui.button("Copy link only").clicked() {
                                    self.copy_text(ctx, url);
                                    ui.close_menu();
                                }
                            }
                            if let Some(p) = Self::file_target(text) {
                                if ui.button("Open file").clicked() {
                                    open_url(&p);
                                    ui.close_menu();
                                }
                                if ui.button("Reveal in file manager").clicked() {
                                    reveal_path(&p);
                                    ui.close_menu();
                                }
                            }
                            if let Some(addr) = Self::email_address(text) {
                                if ui.button("Compose email").clicked() {
                                    open_url(&format!("mailto:{}", addr));
                                    ui.close_menu();
                                }
                            }
                        }
                        if ui.button("View full text").clicked() {
                            self.view_item = Some(item.id);
                            ui.close_menu();
                        }
                        if ui.button("Find & replace…").clicked() {
                            self.fr_target = Some(item.id);
                            self.fr_find.clear();
                            self.fr_repl.clear();
                            self.show_findreplace = true;
                            ui.close_menu();
                        }
                        if ui.button(if item.pinned { "Unpin" } else { "Pin" }).clicked() {
                            self.selected = Some(i);
                            self.toggle_pin();
                            ui.close_menu();
                        }
                        if ui
                            .button(if item.burn {
                                "Don't delete after copy"
                            } else {
                                "Copy once (delete after copy)"
                            })
                            .clicked()
                        {
                            {
                            let is_burn = self
                                .items
                                .iter()
                                .find(|x| x.id == item.id)
                                .map(|x| x.burn)
                                .unwrap_or(false);
                            if let Some(found) = self.items.iter_mut().find(|x| x.id == item.id) {
                                found.burn = !found.burn;
                            }
                            self.save_items();
                            self.status = Some(if !is_burn {
                                "Will delete after next copy".into()
                            } else {
                                "Burn disabled".into()
                            });
                        }
                            ui.close_menu();
                        }
                        if ui.button("Save as snippet").clicked() {
                            self.selected = Some(i);
                            self.save_selected_as_snippet();
                            ui.close_menu();
                        }
                        if ui.button("Speak (TTS)").clicked() {
                            self.selected = Some(i);
                            self.speak_selected();
                            ui.close_menu();
                        }
                        if let Some(text) = &item.text {
                            if ui.button("Copy as plain text").clicked() {
                                self.selected = Some(i);
                                self.copy_item_plain(ctx, i);
                                ui.close_menu();
                            }
                            ui.menu_button("Extract", |ui| {
                                for (name, items) in [
                                    ("URLs", extract_urls(text)),
                                    ("Emails", extract_emails(text)),
                                    ("IP addresses", extract_ips(text)),
                                    ("Phone numbers", extract_phones(text)),
                                ] {
                                    if !items.is_empty()
                                        && ui
                                            .button(format!("{} ({})", name, items.len()))
                                            .clicked()
                                    {
                                        self.show_extract(&format!("Extracted: {}", name), items);
                                        ui.close_menu();
                                    }
                                }
                                if ui.button("All (URLs, emails, IPs, phones)").clicked() {
                                    let mut all = extract_urls(text);
                                    all.extend(extract_emails(text));
                                    all.extend(extract_ips(text));
                                    all.extend(extract_phones(text));
                                    self.show_extract("Extracted items", unique_keep_order(&all));
                                    ui.close_menu();
                                }
                            });
                            ui.menu_button("Generate", |ui| {
                                for (name, out) in [
                                    ("UUID (v4)", uuid_v4()),
                                    ("Password — 12 chars", random_password(12, true, true, true)),
                                    ("Password — 16 chars", random_password(16, true, true, true)),
                                    ("Password — 20 chars", random_password(20, true, true, true)),
                                    ("PIN — 6 digits", random_password(6, false, true, false)),
                                ] {
                                    if ui.button(name).clicked() {
                                        self.copy_text(ctx, out);
                                        ui.close_menu();
                                    }
                                }
                            });
                            if ui
                                .button("Copy as QR image")
                                .on_hover_text("Generates a QR code of this text and puts it on the clipboard")
                                .clicked()
                            {
                                if self.qr_to_clipboard(text) {
                                    self.maybe_unlock("used_qr");
                                    self.status = Some("QR code copied as image".into());
                                } else {
                                    self.status = Some("Failed to generate QR code".into());
                                }
                                ui.close_menu();
                            }
                        }
                        if item.image.is_some() {
                            if ui.button("Copy text from image (OCR)").clicked() {
                                self.ocr_item(ctx, item.id);
                                ui.close_menu();
                            }
                            if ui.button("Read QR code from image").clicked() {
                                self.qr_read_item(ctx, item.id);
                                ui.close_menu();
                            }
                        }
                        if !item.files.is_empty() {
                            if ui.button("Copy file paths as text").clicked() {
                                self.copy_text(ctx, item.files.join("\n"));
                                ui.close_menu();
                            }
                        }
                        if ui.button("Diff with selection…").clicked() {
                            let others: Vec<u64> = self
                                .multi
                                .iter()
                                .copied()
                                .filter(|id| *id != item.id)
                                .collect();
                            if others.len() == 1 {
                                self.open_diff(item.id, others[0]);
                            } else {
                                self.status = Some(
                                    "Ctrl+click exactly one other item to diff against".into(),
                                );
                            }
                            ui.close_menu();
                        }
                        if ui.button("Edit note…").clicked() {
                            self.open_note_dialog(item.id);
                            ui.close_menu();
                        }
                        ui.menu_button("Transformations", |ui| {
                            for (name, action) in [
                                ("Uppercase", "uppercase"),
                                ("Lowercase", "lowercase"),
                                ("Cycle case (lower → UPPER → Title)", "cyclecase"),
                                ("Trim whitespace", "trim"),
                                ("URL encode", "urlencode"),
                                ("Strip newlines", "stripnewlines"),
                            ] {
                                if ui.button(name).clicked() {
                                    self.selected = Some(i);
                                    self.transform_selected(ctx, action);
                                    ui.close_menu();
                                }
                            }
                        });
                        let text = item.text.as_deref().unwrap_or("");
                        let color = Self::parse_color(text);
                        let can_json = Self::is_valid_json(text);
                        let can_b64 = Self::valid_base64(text);
                        let math = Self::math_eval(text);
                        ui.menu_button("Tools", |ui| {
                            if let Some((r, g, b)) = color {
                                let (rgb, hsl, cmyk) = Self::color_formats(r, g, b);
                                for (label, out) in [
                                    ("Copy as RGB", rgb),
                                    ("Copy as HSL", hsl),
                                    ("Copy as CMYK", cmyk),
                                ] {
                                    if ui.button(label).clicked() {
                                        self.copy_text(ctx, out);
                                        self.status = Some("Color copied".into());
                                        ui.close_menu();
                                    }
                                }
                                ui.separator();
                            }
                            if can_json {
                                if ui.button("Format JSON (pretty)").clicked() {
                                    if let Some(out) = Self::json_pretty(text) {
                                        self.copy_text(ctx, out);
                                        self.status = Some("Formatted JSON copied".into());
                                    }
                                    ui.close_menu();
                                }
                                if ui.button("Minify JSON").clicked() {
                                    if let Some(out) = Self::json_minify(text) {
                                        self.copy_text(ctx, out);
                                        self.status = Some("Minified JSON copied".into());
                                    }
                                    ui.close_menu();
                                }
                                ui.separator();
                            }
                            if ui.button("Encode Base64").clicked() {
                                self.copy_text(ctx, Self::base64_encode(text));
                                self.status = Some("Base64 copied".into());
                                ui.close_menu();
                            }
                            if ui.add_enabled(can_b64, egui::Button::new("Decode Base64")).clicked() {
                                if let Some(out) = Self::base64_decode(text) {
                                    self.copy_text(ctx, out);
                                    self.status = Some("Decoded Base64 copied".into());
                                }
                                ui.close_menu();
                            }
                            ui.separator();
                            for (name, algo) in [("Copy MD5", "md5"), ("Copy SHA-1", "sha1"), ("Copy SHA-256", "sha256")] {
                                if ui.button(name).clicked() {
                                    self.copy_text(ctx, Self::hash_hex(text, algo));
                                    self.status = Some(format!("{} copied", &name[5..]));
                                    ui.close_menu();
                                }
                            }
                            ui.separator();
                            if let Some(v) = math {
                                let preview = Self::format_number(v);
                                if ui.button(format!("Calculate: = {}", preview)).clicked() {
                                    self.copy_text(ctx, preview);
                                    self.status = Some("Result copied".into());
                                    ui.close_menu();
                                }
                            }
                            if ui.button("Copy counts (words/chars/lines)").clicked() {
                                self.copy_text(ctx, Self::counts_string(text));
                                self.status = Some("Counts copied".into());
                                ui.close_menu();
                            }
                            if Self::redact_cards(text) != text {
                                if ui
                                    .button("Copy with card numbers redacted")
                                    .on_hover_text("Replaces 13-19 digit card numbers, keeping the last 4 digits")
                                    .clicked()
                                {
                                    self.copy_text(ctx, Self::redact_cards(text));
                                    self.status = Some("Redacted copy on clipboard".into());
                                    ui.close_menu();
                                }
                            }
                            if let Some(ts) = Self::parse_date_str(text) {
                                ui.separator();
                                let iso = chrono::DateTime::from_timestamp(ts, 0)
                                    .map(|d| d.with_timezone(&chrono::Local).format("%Y-%m-%d %H:%M:%S").to_string())
                                    .unwrap_or_default();
                                if ui.button(format!("Copy ISO date ({})", iso)).clicked() {
                                    self.copy_text(ctx, iso);
                                    self.status = Some("Date copied".into());
                                    ui.close_menu();
                                }
                                if ui.button("Copy Unix seconds").clicked() {
                                    self.copy_text(ctx, ts.to_string());
                                    self.status = Some("Timestamp copied".into());
                                    ui.close_menu();
                                }
                                if ui.button("Copy Unix millis").clicked() {
                                    self.copy_text(ctx, (ts * 1000).to_string());
                                    self.status = Some("Timestamp copied".into());
                                    ui.close_menu();
                                }
                            }
                            if let Some((v, from)) = Self::parse_measure(text) {
                                ui.separator();
                                for (label, f) in Self::convert_measure(v, from) {
                                    if ui
                                        .button(format!("Copy as {} ({})", label, Self::format_number(f)))
                                        .clicked()
                                    {
                                        self.copy_text(ctx, format!("{} {}", Self::format_number(f), label));
                                        self.status = Some("Converted value copied".into());
                                        ui.close_menu();
                                    }
                                }
                            }
                            let int = Self::parse_int(text);
                            let float = Self::parse_float(text);
                            if int.is_some() || float.is_some() {
                                ui.separator();
                                if let Some(n) = int {
                                    if ui.button("Copy with thousand separators").clicked() {
                                        self.copy_text(ctx, Self::thousands(n));
                                        self.status = Some("Number copied".into());
                                        ui.close_menu();
                                    }
                                    if ui.button("Copy binary").clicked() {
                                        self.copy_text(ctx, format!("0b{:b}", n.abs()));
                                        self.status = Some("Binary copied".into());
                                        ui.close_menu();
                                    }
                                    if ui.button("Copy hex").clicked() {
                                        self.copy_text(ctx, format!("0x{:X}", n.abs()));
                                        self.status = Some("Hex copied".into());
                                        ui.close_menu();
                                    }
                                    if ui.button("Copy octal").clicked() {
                                        self.copy_text(ctx, format!("0o{:o}", n.abs()));
                                        self.status = Some("Octal copied".into());
                                        ui.close_menu();
                                    }
                                    if ui.button("Copy ordinal").clicked() {
                                        self.copy_text(ctx, Self::ordinal(n));
                                        self.status = Some("Ordinal copied".into());
                                        ui.close_menu();
                                    }
                                    if let Some(r) = Self::roman(n) {
                                        if ui.button("Copy Roman numerals").clicked() {
                                            self.copy_text(ctx, r);
                                            self.status = Some("Roman numerals copied".into());
                                            ui.close_menu();
                                        }
                                    }
                                } else if let Some(n) = float {
                                    if ui.button("Copy with thousand separators").clicked() {
                                        self.copy_text(ctx, Self::thousands_f(n));
                                        self.status = Some("Number copied".into());
                                        ui.close_menu();
                                    }
                                }
                                if ui.button("Copy without separators").clicked() {
                                    self.copy_text(ctx, text.replace(',', ""));
                                    self.status = Some("Number copied".into());
                                    ui.close_menu();
                                }
                            }
                            if text.contains('{') && text.contains('}') {
                                ui.separator();
                                if ui
                                    .button("Fill placeholders ({clip}, {date}, {time})")
                                    .on_hover_text("Replaces {clip} with the current clipboard, {date}, {time} and {datetime}")
                                    .clicked()
                                {
                                    let clip = self.clipboard.get_text().unwrap_or_default();
                                    let now = chrono::Local::now();
                                    let out = text
                                        .replace("{clip}", &clip)
                                        .replace("{date}", &now.format("%Y-%m-%d").to_string())
                                        .replace("{time}", &now.format("%H:%M:%S").to_string())
                                        .replace("{datetime}", &now.format("%Y-%m-%d %H:%M:%S").to_string());
                                    self.copy_text(ctx, out);
                                    self.maybe_unlock("used_template");
                                    self.status = Some("Template filled and copied".into());
                                    ui.close_menu();
                                }
                            }
                            ui.separator();
                            ui.menu_button("Line tools", |ui| {
                                let lines: Vec<&str> = text.lines().collect();
                                let numbered = lines
                                    .iter()
                                    .enumerate()
                                    .map(|(i, l)| format!("{:>4}  {}", i + 1, l))
                                    .collect::<Vec<_>>()
                                    .join("\n");
                                let mut sorted = lines.to_vec();
                                sorted.sort();
                                let sorted = sorted.join("\n");
                                let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
                                let deduped = lines
                                    .iter()
                                    .filter(|l| seen.insert(l.to_string()))
                                    .cloned()
                                    .collect::<Vec<_>>()
                                    .join("\n");
                                let reversed = lines.iter().rev().cloned().collect::<Vec<_>>().join("\n");
                                let no_blank = lines
                                    .iter()
                                    .filter(|l| !l.trim().is_empty())
                                    .cloned()
                                    .collect::<Vec<_>>()
                                    .join("\n");
                                for (label, out) in [
                                    ("Copy numbered lines", numbered),
                                    ("Copy sorted lines", sorted),
                                    ("Copy deduplicated lines", deduped),
                                    ("Copy reversed lines", reversed),
                                    ("Copy without blank lines", no_blank),
                                ] {
                                    if ui.button(label).clicked() {
                                        self.copy_text(ctx, out);
                                        self.status = Some("Lines copied".into());
                                        ui.close_menu();
                                    }
                                }
                            });
                            ui.menu_button("Wrap", |ui| {
                                for (label, w) in [
                                    ("Quotes", "\""),
                                    ("Parentheses", "()"),
                                    ("Brackets", "[]"),
                                    ("Braces", "{}"),
                                    ("Backticks", "`"),
                                    ("Code fence", "```"),
                                ] {
                                    if ui.button(label).clicked() {
                                        let out = if w.chars().count() == 1 {
                                            format!("{}{}{}", w, text, w)
                                        } else {
                                            let mut cs = w.chars();
                                            let a = cs.next().unwrap_or('(');
                                            let b = cs.next().unwrap_or(')');
                                            format!("{}{}{}", a, text, b)
                                        };
                                        self.copy_text(ctx, out);
                                        self.status = Some("Wrapped and copied".into());
                                        ui.close_menu();
                                    }
                                }
                            });
                            ui.menu_button("Tabs & newlines", |ui| {
                                for (label, out) in [
                                    ("Convert tabs to 4 spaces", text.replace('\t', "    ")),
                                    ("Convert CRLF to LF", text.replace("\r\n", "\n")),
                                    ("Convert LF to CRLF", text.replace('\n', "\r\n")),
                                ] {
                                    if ui.button(label).clicked() {
                                        self.copy_text(ctx, out);
                                        self.status = Some("Converted and copied".into());
                                        ui.close_menu();
                                    }
                                }
                            });
                            if !self.settings.external_cmd.trim().is_empty() {
                                if ui
                                    .button("Run external command")
                                    .on_hover_text(&self.settings.external_cmd)
                                    .clicked()
                                {
                                    match self.run_external(text) {
                                        Some(out) if !out.is_empty() => {
                                            self.copy_text(ctx, out);
                                            self.maybe_unlock("used_external");
                                            self.status = Some("Command output copied".into());
                                        }
                                        Some(_) => {
                                            self.status = Some("Command ran but produced no output".into());
                                        }
                                        None => {
                                            self.status = Some("External command failed".into());
                                        }
                                    }
                                    ui.close_menu();
                                }
                            }
                        });
                        ui.menu_button("Tags", |ui| {
                            if ui.button("Add tag…").clicked() {
                                self.tag_target = Some(item.id);
                                self.tag_input.clear();
                                self.show_tag_dialog = true;
                                ui.close_menu();
                            }
                            if !item.tags.is_empty() {
                                ui.separator();
                                for t in &item.tags {
                                    if ui.button(format!("Remove '{}'", t)).clicked() {
                                        self.remove_tag(item.id, t);
                                        self.save_items();
                                        self.status = Some(format!("Removed tag '{}'", t));
                                        ui.close_menu();
                                    }
                                }
                            }
                        });
                        ui.separator();
                        if ui.button("Delete").clicked() {
                            self.selected = Some(i);
                            self.delete_selected();
                            ui.close_menu();
                        }
                    });
                }
            });
    }

    fn grid_ui(&mut self, ctx: &egui::Context, ui: &mut egui::Ui, filtered: &[Item]) {
        if filtered.is_empty() {
            ui.add_space(12.0);
            ui.centered_and_justified(|ui| {
                ui.label(egui::RichText::new("Copy something — it will appear here").weak());
            });
            return;
        }
        let card_w = 132.0;
        let card_h = 116.0;
        let spacing = 8.0;
        let per_row = ((ui.available_width() + spacing) / (card_w + spacing)).max(1.0) as usize;
        egui::ScrollArea::vertical()
            .auto_shrink([false, false])
            .show_rows(ui, card_h + spacing + 4.0, filtered.len().div_ceil(per_row), |ui, range| {
                for r in range {
                    ui.horizontal(|ui| {
                        for j in 0..per_row {
                            let idx = r * per_row + j;
                            let Some(item) = filtered.get(idx) else { break };
                            let selected = self.selected == Some(idx);
                            let in_multi = self.multi.contains(&item.id);
                            let bg = if in_multi {
                                egui::Color32::from_rgb(20, 60, 90)
                            } else if selected {
                                egui::Color32::from_gray(70)
                            } else {
                                ui.visuals().extreme_bg_color
                            };
                            let tooltip = item
                                .text
                                .as_deref()
                                .map(|t| t.chars().take(800).collect::<String>())
                                .or_else(|| {
                                    item.image.as_ref().map(|img| {
                                        format!("[image] {}x{} ({} KB)", img.w, img.h, img.png.len() / 1024)
                                    })
                                })
                                .unwrap_or_default();
                            let frame = egui::Frame::default()
                                .fill(bg)
                                .corner_radius(4.0)
                                .inner_margin(4.0)
                                .show(ui, |ui| {
                                    ui.set_width(card_w - 8.0);
                                    if let Some(tex) = self.thumb(ctx, item) {
                                        ui.add(
                                            egui::Image::new(&tex)
                                                .fit_to_exact_size(egui::vec2(card_w - 8.0, 78.0)),
                                        );
                                    } else if let Some(text) = &item.text {
                                        let one_line: String = text.replace('\n', " ");
                                        let clipped: String = one_line.chars().take(44).collect();
                                        ui.label(
                                            egui::RichText::new(if item.pinned {
                                                format!("[P] {}", clipped)
                                            } else {
                                                clipped
                                            })
                                            .weak(),
                                        );
                                    }
                                    let sub = if item.image.is_some() {
                                        item.image.as_ref().map(|img| format!("{}x{}", img.w, img.h))
                                    } else {
                                        Some(Self::rel_time(Self::now(), item.time))
                                    };
                                    if let Some(s) = sub {
                                        ui.label(egui::RichText::new(s).small().weak());
                                    }
                                });
                            let resp = frame.response.on_hover_text(tooltip);
                            if resp.clicked() && ctx.input(|i| i.modifiers.ctrl) {
                                if self.multi.contains(&item.id) {
                                    self.multi.remove(&item.id);
                                } else {
                                    self.multi.insert(item.id);
                                }
                            } else if resp.clicked() {
                                self.selected = Some(idx);
                                self.multi.clear();
                                self.copy_item(ctx, idx);
                            }
                            resp.context_menu(|ui| {
                                ui.set_min_width(180.0);
                                if ui.button("Copy").clicked() {
                                    self.selected = Some(idx);
                                    self.copy_item(ctx, idx);
                                    ui.close_menu();
                                }
                                if ui
                                    .button(if item.pinned { "Unpin" } else { "Pin" })
                                    .clicked()
                                {
                                    self.selected = Some(idx);
                                    self.toggle_pin();
                                    ui.close_menu();
                                }
                                if ui.button("View full text").clicked() {
                                    self.view_item = Some(item.id);
                                    ui.close_menu();
                                }
                                ui.separator();
                                if ui.button("Delete").clicked() {
                                    self.selected = Some(idx);
                                    self.delete_selected();
                                    ui.close_menu();
                                }
                            });
                        }
                    });
                }
            });
    }

    fn footer_ui(&mut self, ctx: &egui::Context, ui: &mut egui::Ui) {
        ui.add_space(4.0);
        ui.horizontal(|ui| {
            let enabled = self.selected.is_some() || !self.multi.is_empty();
            if ui.add_enabled(enabled, egui::Button::new("Copy")).clicked() {
                self.copy_selected(ctx);
            }
            if ui.add_enabled(enabled, egui::Button::new("Pin")).clicked() {
                self.toggle_pin();
            }
            if ui.add_enabled(enabled, egui::Button::new("View")).clicked() {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.view_item = Some(item.id);
                    }
                }
            }
            if ui.add_enabled(enabled, egui::Button::new("Delete")).clicked() {
                self.delete_selected();
            }
            if ui
                .add_enabled(self.multi.len() >= 2, egui::Button::new("Combine"))
                .on_hover_text("Join the text of Ctrl+clicked items with newlines and copy")
                .clicked()
            {
                self.combine_selected(ctx);
            }
            if ui
                .button("Random")
                .on_hover_text("Copy a random item from history")
                .clicked()
            {
                self.random_item(ctx);
            }
            if self.confirm_clear {
                if ui.button("Really clear all?").clicked() {
                    self.last_deleted = self.items.clone();
                    self.trash.extend(self.last_deleted.iter().cloned());
                    self.trash.truncate(100);
                    self.items.clear();
                    self.selected = None;
                    self.multi.clear();
                    self.confirm_clear = false;
                    self.thumbs.clear();
                    self.save_items();
                    self.save_trash();
                    self.status = Some("History cleared (Ctrl+Z to undo)".into());
                }
            } else if ui.button("Clear").clicked() {
                self.confirm_clear = true;
            }
            if ui.button("Trash").on_hover_text(format!(
                "{} deleted item{} (Ctrl+Z to undo)",
                self.trash.len(),
                if self.trash.len() == 1 { "" } else { "s" }
            )).clicked() {
                self.show_trash = !self.show_trash;
            }
            if ui.button("Commands").clicked() {
                self.show_palette = !self.show_palette;
            }
            if ui.button("Queue").on_hover_text(format!(
                "{}: queue clipboard · {}: paste next ({} queued)",
                QUEUE_HOTKEY,
                PASTE_HOTKEY,
                self.queue.len()
            )).clicked() {
                self.queue_push();
            }
            ui.separator();
            if let Some(s) = &self.status {
                ui.label(egui::RichText::new(s).weak());
            }
        });
        ui.add_space(4.0);
    }

    fn settings_ui(&mut self, ctx: &egui::Context) {
        let mut changed = false;
        let mut toggled_autostart = false;
        let mut toggled_encrypt = false;
        let mut expand_changed = false;
        let mut open = self.show_settings;
        egui::Window::new("Settings")
            .open(&mut open)
            .default_size([460.0, 480.0])
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    ui.heading("History");
                    ui.horizontal(|ui| {
                        ui.label("Max items:");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.max_items).range(100..=1_000_000))
                            .changed();
                    });
                    ui.horizontal(|ui| {
                        ui.label("Poll interval (ms):");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.poll_ms).range(100..=10_000))
                            .changed();
                    });
                    ui.horizontal(|ui| {
                        ui.label("Max chars per item:");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.max_item_chars).range(1000..=10_000_000))
                            .changed();
                    });
                    ui.horizontal(|ui| {
                        ui.label("Auto-delete older than (days, 0 = off):");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.retention_days).range(0..=3650))
                            .changed();
                    });
                    ui.add_space(8.0);
                    ui.heading("Behavior");
                    changed |= ui
                        .checkbox(&mut self.settings.auto_paste, "Auto-paste after choosing an item")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.start_hidden, "Start hidden in the tray")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.paused, "Pause recording")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.toast_on_capture, "Show a desktop notification when something is captured")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.smart_sections, "Show section headers (Pinned) in the list")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.auto_redact, "Auto-redact credit card numbers on capture")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.capture_files, "Capture copied file lists (Windows)")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.capture_rich_text, "Capture rich text (HTML) when copying formatted text (Windows)")
                        .changed();
                    changed |= ui
                        .checkbox(
                            &mut self.settings.keep_pinned_only,
                            "Keep only pinned items when the app restarts",
                        )
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.autostart, "Start when I log in")
                        .changed();
                    if self.settings.autostart {
                        toggled_autostart = true;
                    }
                    ui.horizontal(|ui| {
                        ui.label("Theme:");
                        let mut idx = if self.settings.system_theme {
                            0
                        } else if self.settings.dark {
                            2
                        } else {
                            1
                        };
                        egui::ComboBox::from_id_salt("theme")
                            .selected_text(["System", "Light", "Dark"][idx])
                            .show_ui(ui, |ui| {
                                if ui.selectable_label(idx == 0, "System").clicked() {
                                    idx = 0;
                                }
                                if ui.selectable_label(idx == 1, "Light").clicked() {
                                    idx = 1;
                                }
                                if ui.selectable_label(idx == 2, "Dark").clicked() {
                                    idx = 2;
                                }
                            });
                        if idx != if self.settings.system_theme {
                            0
                        } else if self.settings.dark {
                            2
                        } else {
                            1
                        } {
                            self.settings.system_theme = idx == 0;
                            self.settings.dark = idx == 2;
                            changed = true;
                        }
                    });
                    ui.horizontal(|ui| {
                        ui.label("Font scale:");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.font_scale).range(0.8..=2.0))
                            .changed();
                    });
                    ui.horizontal(|ui| {
                        ui.label("Accent color:");
                        let mut col = self.settings.accent.unwrap_or([58, 134, 255]);
                        if ui.color_edit_button_srgb(&mut col).changed() {
                            self.settings.accent = Some(col);
                            changed = true;
                        }
                        if ui.small_button("Reset").on_hover_text("Back to default accent").clicked() {
                            self.settings.accent = None;
                            changed = true;
                        }
                    });
                    changed |= ui
                        .checkbox(&mut self.settings.large_print, "Large print (bigger UI)")
                        .changed();
                    ui.add_space(8.0);
                    ui.heading("Paste method per app");
                    ui.label("Some apps block Ctrl+V. One per line: window title | typed");
                    ui.label("('typed' presses each character like a keyboard, 'ctrlv' uses Ctrl+V)");
                    changed |= ui
                        .add(
                            egui::TextEdit::multiline(&mut self.settings.paste_methods)
                                .desired_rows(3)
                                .hint_text("Terminal | typed\nNotepad | ctrlv"),
                        )
                        .changed();
                    ui.add_space(8.0);
                    ui.heading("Snippet expansion");
                    ui.label("Type a snippet's name followed by the trigger character anywhere — it is replaced with the snippet text.");
                    ui.label("Works in any app via a global keyboard hook (Windows only).");
                    if ui
                        .checkbox(&mut self.settings.snippet_expand, "Enable global snippet expansion")
                        .changed()
                    {
                        changed = true;
                        expand_changed = true;
                    }
                    ui.horizontal(|ui| {
                        ui.label("Trigger character:");
                        let resp = ui.add(
                            egui::TextEdit::singleline(&mut self.settings.expand_trigger)
                                .desired_width(40.0)
                                .char_limit(1),
                        );
                        changed |= resp.changed();
                    });
                    ui.label("Example: snippet named 'sig' → type 'sig;' anywhere.");
                    ui.add_space(8.0);
                    ui.heading("OCR command");
                    ui.horizontal(|ui| {
                        let label = ui.label("Executable:");
                        let resp = ui.add(
                            egui::TextEdit::singleline(&mut self.settings.ocr_cmd)
                                .id(egui::Id::new("ocr_cmd"))
                                .desired_width(200.0)
                                .hint_text("tesseract"),
                        );
                        changed |= resp.clone().labelled_by(label.id).changed();
                    });
                    ui.label("Used as '<cmd> <image.png> stdout'. Install tesseract for 'Copy text from image'.");
                    ui.add_space(8.0);
                    ui.heading("Search");
                    changed |= ui
                        .checkbox(&mut self.settings.regex_search, "Regular expressions")
                        .changed();
                    changed |= ui
                        .checkbox(&mut self.settings.fuzzy_search, "Fuzzy matching (fzf-style subsequences)")
                        .on_hover_text("'hlwr' matches 'hello world'; works with the 'Fuzzy' toggle in the header too")
                        .changed();
                    self.regex_on = self.settings.regex_search;
                    ui.add_space(8.0);
                    ui.heading("Ignore apps");
                    ui.label("Don't record while any of these window titles are focused (comma separated):");
                    changed |= ui
                        .add(
                            egui::TextEdit::singleline(&mut self.settings.ignore_apps)
                                .hint_text("e.g. Password Manager, 1Password"),
                        )
                        .changed();
                    ui.add_space(8.0);
                    ui.heading("Ignore content patterns");
                    ui.label("Skip recording any text matching one of these regular expressions (one per line):");
                    changed |= ui
                        .add(
                            egui::TextEdit::multiline(&mut self.settings.ignore_patterns)
                                .desired_rows(3)
                                .hint_text("^OTP: |password=.*"),
                        )
                        .changed();
                    ui.add_space(8.0);
                    ui.heading("Auto-pin patterns");
                    ui.label("Pin any text matching one of these regular expressions (one per line):");
                    changed |= ui
                        .add(
                            egui::TextEdit::multiline(&mut self.settings.auto_pin_patterns)
                                .desired_rows(3)
                                .hint_text("https://github.com/my-repo|^ID: "),
                        )
                        .changed();
                    ui.add_space(8.0);
                    ui.horizontal(|ui| {
                        ui.label("Skip duplicate captures within (seconds, 0 = off):");
                        changed |= ui
                            .add(egui::DragValue::new(&mut self.settings.dedupe_secs).range(0..=3600))
                            .changed();
                    });
                    ui.add_space(8.0);
                    ui.heading("Run-on-copy rules");
                    ui.label("One per line: pattern|action  (actions: upper, lower, trim, cap, nospace)");
                    changed |= ui
                        .add(
                            egui::TextEdit::multiline(&mut self.rules_editor)
                                .desired_rows(4)
                                .hint_text("secret.*|upper"),
                        )
                        .changed();
                    if changed {
                        self.settings.rules = self
                            .rules_editor
                            .lines()
                            .filter_map(|l| {
                                let mut parts = l.splitn(2, '|');
                                let p = parts.next()?.trim();
                                let a = parts.next()?.trim();
                                if p.is_empty() {
                                    return None;
                                }
                                Some(Rule { pattern: p.into(), action: a.into() })
                            })
                            .collect();
                    }
                    ui.add_space(8.0);
                    ui.heading("External command");
                    ui.horizontal(|ui| {
                        let label = ui.label("Command template ({clip} = text):");
                        let resp = ui.add(
                            egui::TextEdit::singleline(&mut self.settings.external_cmd)
                                .id(egui::Id::new("external_cmd"))
                                .hint_text(r#"python -c "print(len('{clip}'))""#),
                        );
                        changed |= resp.clone().labelled_by(label.id).changed();
                    });
                    ui.label("Output is copied to the clipboard. Run it from the item menu → Tools.");
                    ui.add_space(8.0);
                    ui.heading("Security");
                    if ui
                        .checkbox(&mut self.settings.encrypt, "Encrypt history (Windows Credential Manager / keyring)")
                        .changed()
                    {
                        changed = true;
                        toggled_encrypt = true;
                    }
                    changed |= ui
                        .checkbox(&mut self.settings.lock_on_hide, "Lock when the window is hidden")
                        .on_hover_text(format!("When locked, recording stops until the PIN is entered ({})", LOCK_HOTKEY))
                        .changed();
                    ui.horizontal(|ui| {
                        ui.label("PIN (leave empty to remove):");
                        ui.add(
                            egui::TextEdit::singleline(&mut self.pin_new)
                                .password(true)
                                .desired_width(100.0)
                                .hint_text("PIN"),
                        );
                        if ui.button("Set PIN").clicked() {
                            let pin = self.pin_new.clone();
                            self.set_pin(&pin);
                            self.pin_new.clear();
                        }
                    });
                    ui.label(format!("Lock now with {} or the tray menu.", LOCK_HOTKEY));
                    ui.add_space(8.0);
                    ui.heading("Data");
                    ui.horizontal(|ui| {
                        if ui.button("Export history...").clicked() {
                            self.export_history();
                        }
                        if ui.button("Import history...").clicked() {
                            self.import_history();
                        }
                    });
                    ui.horizontal(|ui| {
                        if ui.button("Export as Markdown").clicked() {
                            self.export_history_markdown();
                        }
                        if ui.button("Export as HTML").clicked() {
                            self.export_history_html();
                        }
                    });
                    ui.horizontal(|ui| {
                        if ui
                            .button("Export encrypted bundle…")
                            .on_hover_text("Encrypted with your machine key — import on another device to merge histories")
                            .clicked()
                        {
                            self.export_bundle();
                        }
                        if ui.button("Import bundle…").clicked() {
                            self.import_bundle();
                        }
                    });
                    ui.add_space(8.0);
                    ui.heading("Custom data folder");
                    ui.label("Point history, trash and snippets at another folder (e.g. a synced drive).");
                    ui.label("This enables cross-machine file sync. Empty = default folder.");
                    let mut dir = self.settings.data_dir_override.clone().unwrap_or_default();
                    changed |= ui
                        .add(
                            egui::TextEdit::singleline(&mut dir)
                                .hint_text(r"C:\Users\me\Sync\clipboard")
                                .desired_width(f32::INFINITY),
                        )
                        .changed();
                    let new_override = if dir.trim().is_empty() {
                        None
                    } else {
                        Some(dir.trim().to_string())
                    };
                    if new_override != self.settings.data_dir_override {
                        self.settings.data_dir_override = new_override;
                        changed = true;
                    }
                    ui.label("Restart the app for this to take effect.");
                    ui.add_space(8.0);
                    ui.heading("Storage");
                    let size_of = |p: &PathBuf| fs::metadata(p).map(|m| m.len()).unwrap_or(0);
                    ui.label(format!(
                        "History: {} · {} items",
                        Self::human_bytes(size_of(&self.data_file)),
                        self.items.len()
                    ));
                    ui.label(format!(
                        "Trash: {} · {} items",
                        Self::human_bytes(size_of(&self.trash_file)),
                        self.trash.len()
                    ));
                    ui.label(format!(
                        "Settings: {} · snippets: {}",
                        Self::human_bytes(size_of(&self.settings_file)),
                        self.snippets.len()
                    ));
                    ui.label("Backups: clipboard_history.bak1..bak3 are rotated on every launch");
                    ui.add_space(8.0);
                    ui.label(format!("Data file: {}", self.data_file.display()));
                    ui.label(format!("Hotkeys: {} toggle · {} pause", TOGGLE_HOTKEY, PAUSE_HOTKEY));
                });
            });
        self.show_settings = open;
        if changed {
            self.save_settings();
        }
        if toggled_autostart {
            set_autostart(self.settings.autostart);
            self.status = Some(if self.settings.autostart {
                "Will start when you log in".into()
            } else {
                "Autostart disabled".into()
            });
        }
        if toggled_encrypt {
            self.save_items();
            self.status = Some(if self.settings.encrypt {
                "History re-saved encrypted".into()
            } else {
                "History re-saved plain".into()
            });
        }
        if expand_changed {
            if self.settings.snippet_expand {
                Self::sync_expander(&self.settings.expand_trigger, &self.snippets);
                Self::expander_start();
                self.status = Some(
                    "Snippet expansion enabled — type <name><trigger> (e.g. 'sig;') in any app".into(),
                );
            } else {
                Self::expander_stop();
                self.status = Some("Snippet expansion disabled".into());
            }
        }
    }

    fn snippets_ui(&mut self, ctx: &egui::Context) {
        let mut copy_this: Option<String> = None;
        let mut open = self.show_snippets;
        egui::Window::new("Snippets")
            .open(&mut open)
            .default_size([420.0, 380.0])
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
                    if self.snippets.is_empty() {
                        ui.label("No snippets yet. Use the context menu (right-click an item) to save one.");
                    }
                    let mut delete: Option<usize> = None;
                    for (i, snip) in self.snippets.iter().enumerate() {
                        ui.horizontal(|ui| {
                            let label = format!(
                                "{} · {}",
                                snip.name,
                                snip.text.replace('\n', " ").chars().take(40).collect::<String>()
                            );
                            if ui.button(label).clicked() {
                                copy_this = Some(snip.text.clone());
                            }
                            if ui.small_button("X").clicked() {
                                delete = Some(i);
                            }
                        });
                    }
                    if let Some(i) = delete {
                        self.snippets.remove(i);
                        self.save_snippets();
                    }
                });
                ui.separator();
                ui.horizontal(|ui| {
                    ui.label("New:");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.snippet_name)
                            .hint_text("name")
                            .desired_width(100.0),
                    );
                    ui.add(
                        egui::TextEdit::singleline(&mut self.snippet_text)
                            .hint_text("text")
                            .desired_width(140.0),
                    );
                    if ui.button("Add").clicked() {
                        if !self.snippet_name.is_empty() && !self.snippet_text.is_empty() {
                            self.snippets.push(Snippet {
                                name: self.snippet_name.clone(),
                                text: self.snippet_text.clone(),
                            });
                            self.snippet_name.clear();
                            self.snippet_text.clear();
                            self.save_snippets();
                        }
                    }
                });
            });
        self.show_snippets = open;
        if let Some(t) = copy_this {
            self.copy_text(ctx, t);
        }
    }

    fn emoji_ui(&mut self, ctx: &egui::Context) {
        if self.show_emoji {
            self.maybe_unlock("used_emoji");
        }
        let mut picked: Option<String> = None;
        let mut open = self.show_emoji;
        let entries = emoji_entries();
        egui::Window::new("Emoji picker")
            .open(&mut open)
            .default_size([460.0, 440.0])
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let label = ui.label("Search emoji:");
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.emoji_search)
                            .id(egui::Id::new("emoji_search"))
                            .hint_text("search by name, e.g. \"grinning\" or \"cat\""),
                    );
                    resp.labelled_by(label.id);
                });
                ui.horizontal(|ui| {
                    ui.label("Category:");
                    egui::ComboBox::from_id_salt("emoji_cat")
                        .selected_text(EMOJI_CATEGORIES[self.emoji_cat])
                        .show_ui(ui, |ui| {
                            for (i, cat) in EMOJI_CATEGORIES.iter().enumerate() {
                                if ui.selectable_label(self.emoji_cat == i, *cat).clicked() {
                                    self.emoji_cat = i;
                                }
                            }
                        });
                });
                ui.separator();
                let query = self.emoji_search.trim().to_lowercase();
                let searching = !query.is_empty();
                egui::ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
                    let mut shown = 0usize;
                    let mut close = false;
                    egui::Grid::new("emoji_grid")
                        .num_columns(10)
                        .spacing([4.0, 4.0])
                        .show(ui, |ui| {
                            for (emoji, name, ci) in &entries {
                                if *ci != self.emoji_cat && !searching {
                                    continue;
                                }
                                let matches = if searching {
                                    emoji.to_lowercase().contains(&query) || name.contains(&query)
                                } else {
                                    *ci == self.emoji_cat
                                };
                                if !matches {
                                    continue;
                                }
                                let btn = egui::Button::new(egui::RichText::new(*emoji).size(17.0));
                                let resp = ui
                                    .add(btn)
                                    .on_hover_text(format!("{} {}", name, emoji));
                                if resp.clicked() {
                                    picked = Some(emoji.to_string());
                                    close = true;
                                }
                                ctx.accesskit_node_builder(resp.id, |node| {
                                    node.set_label(format!("{} {}", name, emoji));
                                });
                                shown += 1;
                            }
                        });
                    if close {
                        return;
                    }
                    ui.label(format!(
                        "Showing {} of {} emojis. Pick one to copy it to the clipboard.",
                        shown,
                        entries.len()
                    ));
                    if shown == 0 {
                        ui.label(format!(
                            "No matches for \"{}\" — try a different name.",
                            query
                        ));
                    }
                });
            });
        self.show_emoji = open;
        if let Some(e) = picked {
            self.copy_text(ctx, e);
        }
    }

    fn palette_commands(&self) -> Vec<(String, String)> {
        let mut cmds: Vec<(String, String)> = vec![
            ("Open settings".into(), "Show the settings window".into()),
            ("Open snippets".into(), "Show the snippets window".into()),
            ("Open emoji picker".into(), "Show the emoji picker".into()),
            ("Open statistics".into(), "Show the statistics window".into()),
            ("Pause / resume recording".into(), "Stop or start capturing the clipboard".into()),
            ("Toggle window visibility".into(), "Show or hide the main window".into()),
            ("Toggle app filter".into(), "Show only items from the focused app".into()),
            ("Queue clipboard".into(), "Add the current clipboard text to the paste queue".into()),
            ("Paste next queued item".into(), "Paste and remove the first queued item".into()),
            ("Clear paste queue".into(), "Remove all queued items".into()),
            ("Copy selection".into(), "Copy the selected item to the clipboard".into()),
            ("Pin / unpin selection".into(), "Pin or unpin the selected item".into()),
            ("Cycle case on selection".into(), "Lower → UPPER → Title case".into()),
            ("Speak selection".into(), "Read the selected item aloud with TTS".into()),
            ("View selection".into(), "Open the full-text viewer".into()),
            ("Delete selection".into(), "Remove the selected item from history".into()),
            ("Copy random item".into(), "Copy a random item from the history".into()),
            ("Combine selection".into(), "Join the text of Ctrl+clicked items and copy".into()),
            ("Open find & replace".into(), "Replace text inside the selected item".into()),
            ("Undo last delete (Ctrl+Z)".into(), "Restore the most recently deleted items".into()),
            ("Open trash".into(), "Browse deleted items and restore them".into()),
            ("Save selection as snippet".into(), "Store the selected text as a snippet".into()),
            ("Copy current date/time".into(), "Copy a timestamp to the clipboard".into()),
            ("Clear history".into(), "Delete all items from the history".into()),
            ("Export history (JSON)".into(), "Save the history to a file".into()),
            ("Export history (Markdown)".into(), "Save the history as a Markdown document".into()),
            ("Export history (HTML)".into(), "Save the history as an HTML page".into()),
            ("Import history (JSON)".into(), "Load items from a file".into()),
            ("Kill switch".into(), "Clear history, queue and clipboard, then hide".into()),
            ("Lock now".into(), "Pause recording and require the PIN to continue".into()),
            ("Diff selected items".into(), "Show a line diff of two Ctrl+clicked items".into()),
            ("OCR selected image".into(), "Read text from the selected image with tesseract".into()),
            ("Read QR from selected image".into(), "Decode a QR code in the selected image".into()),
            ("Generate UUID (v4)".into(), "Copy a fresh UUID to the clipboard".into()),
            ("Copy selection as plain text".into(), "Collapse whitespace and copy".into()),
            ("Edit note on selection".into(), "Attach a private note to the selected item".into()),
            ("Export encrypted bundle".into(), "Save history encrypted for import elsewhere".into()),
            ("Import bundle".into(), "Merge history from an encrypted bundle".into()),
        ];
        if !self.queue.is_empty() {
            cmds.insert(
                0,
                (
                    "Paste next queued item".to_string(),
                    format!("Paste item 1 of {} (queue)", self.queue.len()),
                ),
            );
        }
        cmds
    }

    fn run_palette_command(&mut self, ctx: &egui::Context, cmd: &str) {
        match cmd {
            "Open settings" => self.show_settings = true,
            "Open snippets" => self.show_snippets = true,
            "Open emoji picker" => self.show_emoji = true,
            "Open statistics" => self.show_stats = true,
            "Pause / resume recording" => self.toggle_pause(),
            "Toggle window visibility" => self.toggle_window(ctx),
            "Toggle app filter" => self.app_filter = !self.app_filter,
            "Queue clipboard" => self.queue_push(),
            "Paste next queued item" => self.queue_paste_next(ctx),
            "Clear paste queue" => {
                self.queue.clear();
                self.status = Some("Paste queue cleared".into());
            }
            "Copy selection" => self.copy_selected(ctx),
            "Pin / unpin selection" => self.toggle_pin(),
            "Cycle case on selection" => self.transform_selected(ctx, "cyclecase"),
            "Speak selection" => self.speak_selected(),
            "View selection" => {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.view_item = Some(item.id);
                    }
                }
            }
            "Delete selection" => self.delete_selected(),
            "Copy random item" => self.random_item(ctx),
            "Combine selection" => self.combine_selected(ctx),
            "Open find & replace" => {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.fr_target = Some(item.id);
                        self.fr_find.clear();
                        self.fr_repl.clear();
                        self.show_findreplace = true;
                    }
                } else {
                    self.status = Some("Select an item first".into());
                }
            }
            "Undo last delete (Ctrl+Z)" => self.undo_delete(),
            "Open trash" => self.show_trash = true,
            "Save selection as snippet" => self.save_selected_as_snippet(),
            "Copy current date/time" => {
                let now = chrono::Local::now().format("%Y-%m-%d %H:%M:%S").to_string();
                self.copy_text(ctx, now);
            }
            "Clear history" => {
                self.last_deleted = self.items.clone();
                self.trash.extend(self.last_deleted.iter().cloned());
                self.trash.truncate(100);
                self.items.clear();
                self.selected = None;
                self.multi.clear();
                self.confirm_clear = false;
                self.thumbs.clear();
                self.save_items();
                self.save_trash();
                self.status = Some("History cleared (Ctrl+Z to undo)".into());
            }
            "Export history (JSON)" => self.export_history(),
            "Export history (Markdown)" => self.export_history_markdown(),
            "Export history (HTML)" => self.export_history_html(),
            "Import history (JSON)" => self.import_history(),
            "Kill switch" => self.kill_switch(ctx),
            "Lock now" => self.lock_now(ctx),
            "Diff selected items" => {
                let ids: Vec<u64> = self.multi.iter().copied().collect();
                if ids.len() == 2 {
                    self.open_diff(ids[0], ids[1]);
                } else {
                    self.status = Some("Ctrl+click exactly 2 items to diff".into());
                }
            }
            "OCR selected image" => {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.ocr_item(ctx, item.id);
                    }
                }
            }
            "Read QR from selected image" => {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.qr_read_item(ctx, item.id);
                    }
                }
            }
            "Generate UUID (v4)" => {
                self.copy_text(ctx, uuid_v4());
                self.status = Some("UUID copied".into());
            }
            "Copy selection as plain text" => {
                if let Some(i) = self.selected {
                    self.copy_item_plain(ctx, i);
                }
            }
            "Edit note on selection" => {
                if let Some(i) = self.selected {
                    if let Some(item) = self.filtered().get(i) {
                        self.open_note_dialog(item.id);
                    }
                }
            }
            "Export encrypted bundle" => self.export_bundle(),
            "Import bundle" => self.import_bundle(),
            _ => {}
        }
    }

    fn palette_ui(&mut self, ctx: &egui::Context) {
        if self.show_palette {
            self.maybe_unlock("used_palette");
        }
        let mut open = self.show_palette;
        let mut chosen: Option<String> = None;
        let commands = self.palette_commands();
        egui::Window::new("Command palette")
            .open(&mut open)
            .default_size([430.0, 360.0])
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let label = ui.label("Type to filter commands:");
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.palette_filter)
                            .id(egui::Id::new("palette_filter"))
                            .hint_text(format!("Search commands ({})", PALETTE_SHORTCUT)),
                    );
                    resp.labelled_by(label.id);
                });
                let q = self.palette_filter.trim().to_lowercase();
                let matches: Vec<(String, String)> = commands
                    .iter()
                    .filter(|(name, desc)| {
                        q.is_empty() || name.to_lowercase().contains(&q) || desc.to_lowercase().contains(&q)
                    })
                    .cloned()
                    .collect();
                let n = matches.len();
                if self.palette_sel >= n {
                    self.palette_sel = n.saturating_sub(1);
                }
                let enter = ctx.input(|i| i.key_pressed(egui::Key::Enter));
                let down = ctx.input(|i| i.key_pressed(egui::Key::ArrowDown));
                let up = ctx.input(|i| i.key_pressed(egui::Key::ArrowUp));
                if down && n > 0 {
                    self.palette_sel = (self.palette_sel + 1) % n;
                }
                if up && n > 0 {
                    self.palette_sel = self.palette_sel.saturating_sub(1);
                }
                egui::ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
                    for (idx, (name, desc)) in matches.iter().enumerate() {
                        let sel = idx == self.palette_sel;
                        let resp = ui.add_sized(
                            [ui.available_width(), 26.0],
                            egui::SelectableLabel::new(sel, format!("{} — {}", name, desc)),
                        );
                        if resp.clicked() {
                            chosen = Some(name.clone());
                        }
                    }
                });
                ui.label(format!(
                    "{} command(s). Enter runs the highlighted one, Escape closes.",
                    n
                ));
                if enter && n > 0 {
                    if let Some((name, _)) = matches.get(self.palette_sel) {
                        chosen = Some(name.clone());
                    }
                }
            });
        self.show_palette = open;
        if let Some(cmd) = chosen {
            self.palette_filter.clear();
            self.palette_sel = 0;
            self.run_palette_command(ctx, &cmd);
        }
    }

    fn stats_ui(&mut self, ctx: &egui::Context) {
        egui::Window::new("Statistics")
            .open(&mut self.show_stats)
            .default_size([360.0, 320.0])
            .show(ctx, |ui| {
                let text_chars: usize = self
                    .items
                    .iter()
                    .filter_map(|i| i.text.as_ref().map(|t| t.len()))
                    .sum();
                let now = Self::now();
                let day_secs = now % 86400;
                let today_start = now - day_secs;
                let today_count = self.items.iter().filter(|i| i.time >= today_start).count();
                let text_items = self.items.iter().filter(|i| i.text.is_some()).count();
                let image_items = self.items.len() - text_items;
                ui.add_space(6.0);
                ui.label(format!("Total items: {}", self.items.len()));
                ui.label(format!("Text items: {} · Image items: {}", text_items, image_items));
                ui.label(format!(
                    "Total text size: {:.1} MB",
                    text_chars as f64 / 1024.0 / 1024.0
                ));
                ui.label(format!("Captured today: {}", today_count));
                ui.label(format!("Pinned: {}", self.items.iter().filter(|i| i.pinned).count()));
                ui.separator();
                ui.label("Last 14 days:");
                let today_local = chrono::Local::now().date_naive();
                let mut counts: Vec<usize> = Vec::new();
                for back in (0..14).rev() {
                    let day = today_local - chrono::Days::new(back);
                    let c = self
                        .items
                        .iter()
                        .filter(|i| {
                            Self::item_day(i.time).map(|(y, m, d)| {
                                (y as i64, m as i64, d as i64) == (day.year() as i64, day.month() as i64, day.day() as i64)
                            })
                            .unwrap_or(false)
                        })
                        .count();
                    counts.push(c);
                }
                let max = counts.iter().copied().max().unwrap_or(1).max(1);
                for (i, c) in counts.iter().enumerate() {
                    let day = today_local - chrono::Days::new(13 - i as u64);
                    let label = format!(
                        "{:02}/{:02}  {}",
                        day.month(),
                        day.day(),
                        if *c > 0 { format!("{}", c) } else { "·".into() }
                    );
                    ui.horizontal(|ui| {
                        ui.label(label);
                        let frac = *c as f32 / max as f32;
                        ui.add(
                            egui::ProgressBar::new(frac)
                                .desired_width(180.0)
                                .show_percentage()
                                .text(if *c > 0 { c.to_string() } else { String::new() }),
                        );
                    });
                }
                ui.separator();
                ui.label("Lifetime:");
                ui.label(format!(
                    "Items captured: {} · Copies made: {}",
                    self.lifetime_added, self.lifetime_copies
                ));
                ui.separator();
                ui.label("Achievements:");
                let unlocked: Vec<&str> = ACHIEVEMENTS
                    .iter()
                    .filter(|(k, _)| self.achievements.iter().any(|a| a == k))
                    .map(|(_, n)| *n)
                    .collect();
                ui.label(format!(
                    "{} of {} unlocked",
                    unlocked.len(),
                    ACHIEVEMENTS.len()
                ));
                for name in unlocked {
                    ui.label(format!("✓ {}", name));
                }
                ui.separator();
                ui.label("Most copied:");
                let mut ranked: Vec<&Item> = self.items.iter().filter(|i| i.copies > 0).collect();
                ranked.sort_by(|a, b| b.copies.cmp(&a.copies));
                for item in ranked.iter().take(6) {
                    let label = item
                        .text
                        .as_deref()
                        .map(|t| t.replace('\n', " ").chars().take(40).collect::<String>())
                        .unwrap_or_else(|| "[image]".into());
                    ui.label(format!("{}×  {}", item.copies, label));
                }
                if ranked.is_empty() {
                    ui.label("(none yet)");
                }
            });
    }

    fn viewer_ui(&mut self, ctx: &egui::Context) {
        let Some(id) = self.view_item else { return };
        let item = self.items.iter().find(|i| i.id == id).cloned();
        let Some(item) = item else {
            self.view_item = None;
            return;
        };
        let mut copy_text = false;
        let mut copy_image = false;
        egui::Window::new("Full text")
            .default_size([560.0, 460.0])
            .show(ctx, |ui| {
                if let Some(text) = &item.text {
                    if self.show_markdown {
                        ui.label(egui::RichText::new("Markdown preview").weak());
                        egui::ScrollArea::vertical()
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                render_markdown(ui, text);
                            });
                    } else {
                        let mut s = text.clone();
                        ui.add(
                            egui::TextEdit::multiline(&mut s)
                                .interactive(false)
                                .desired_width(f32::INFINITY)
                                .desired_rows(14),
                        );
                    }
                    if ui.checkbox(&mut self.show_markdown, "Markdown preview")
                        .on_hover_text("Render the text as Markdown instead of raw text")
                        .changed()
                    {
                        if self.show_markdown {
                            self.maybe_unlock("used_markdown");
                        }
                    }
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        ui.label("Hashes:");
                        for (algo, name) in [("md5", "MD5"), ("sha1", "SHA-1"), ("sha256", "SHA-256")] {
                            let h = hash_of(text, algo);
                            let short: String = h.chars().take(12).collect();
                            if ui
                                .small_button(format!("{} {}", name, short))
                                .on_hover_text(format!("Copy full {} ({})", name, h))
                                .clicked()
                            {
                                self.copy_text(ctx, h);
                            }
                        }
                    });
                } else if let Some(img) = &item.image {
                    if let Some(tex) = self.thumb(ctx, &item) {
                        let max = 420.0;
                        let size = egui::vec2((img.w as f32).min(max), (img.h as f32).min(max));
                        ui.add(egui::Image::new(&tex).max_size(size));
                        ui.label(format!("{}x{} PNG, {} KB", img.w, img.h, img.png.len() / 1024));
                    }
                    ui.horizontal(|ui| {
                        if ui.button("Copy text from image (OCR)").clicked() {
                            self.ocr_item(ctx, item.id);
                        }
                        if ui.button("Read QR code").clicked() {
                            self.qr_read_item(ctx, item.id);
                        }
                    });
                } else if !item.files.is_empty() {
                    ui.label("Copied files:");
                    for f in &item.files {
                        ui.label(format!("  {}", f));
                    }
                    if ui.button("Copy file list").clicked() {
                        set_files_clipboard(&item.files);
                        self.status = Some("Files copied to clipboard".into());
                    }
                }
                if let Some(note) = &item.note {
                    ui.add_space(6.0);
                    ui.label(egui::RichText::new(format!("Note: {}", note)).weak());
                }
                ui.horizontal(|ui| {
                    if ui.button("Copy").clicked() {
                        if let Some(text) = &item.text {
                            match (&item.html, self.settings.capture_rich_text) {
                                (Some(html), _) => {
                                    let _ = self.clipboard.set_html(html, Some(text));
                                    self.status = Some("Copied (with formatting)".into());
                                }
                                _ => copy_text = true,
                            }
                        } else if item.image.is_some() {
                            copy_image = true;
                        } else if !item.files.is_empty() {
                            set_files_clipboard(&item.files);
                            self.status = Some("Files copied to clipboard".into());
                        }
                    }
                    if ui.button("Edit note…").clicked() {
                        self.open_note_dialog(item.id);
                    }
                    if let Some(text) = &item.text {
                        if let Some(url) = find_url(text) {
                            if ui.button("Open in browser").clicked() {
                                open_url(&url);
                            }
                        }
                    }
                    if ui.button("Close").clicked() {
                        self.view_item = None;
                    }
                });
            });
        if copy_text {
            if let Some(text) = &item.text {
                self.copy_text(ctx, text.clone());
            }
        }
        if copy_image {
            self.copy_image(
                &item.image.as_ref().expect("image present"),
            );
            self.status = Some("Copied to clipboard".into());
        }
        if !self.view_item.is_some() {
            self.show_markdown = false;
        }
    }
}

impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.apply_theme(ctx);

        #[cfg(target_os = "linux")]
        if SHOW_REQUESTED.swap(false, Ordering::Relaxed) {
            self.window_visible = true;
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
            ctx.request_repaint();
        }

        if self.first_frame {
            self.first_frame = false;
            self.load_snippets();
            if self.settings.keep_pinned_only && !self.items.is_empty() {
                let removed = self.items.len() - self.items.iter().filter(|i| i.pinned).count();
                self.items.retain(|i| i.pinned);
                self.save_items();
                if removed > 0 {
                    self.status = Some(format!("Restart cleanup: removed {} unpinned item(s)", removed));
                }
            }
            if self.settings.start_hidden {
                self.window_visible = false;
                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            }
        }

        while let Ok(event) = TrayIconEvent::receiver().try_recv() {
            if let TrayIconEvent::Click { button, button_state, .. } = event {
                if button == MouseButton::Left && button_state == MouseButtonState::Up {
                    self.toggle_window(ctx);
                }
            }
        }
        while let Ok(event) = MenuEvent::receiver().try_recv() {
            match event.id.as_ref() {
                "toggle" => self.toggle_window(ctx),
                "clear" => {
                    self.last_deleted = self.items.clone();
                    self.trash.extend(self.last_deleted.iter().cloned());
                    self.trash.truncate(100);
                    self.items.clear();
                    self.selected = None;
                    self.multi.clear();
                    self.thumbs.clear();
                    self.save_items();
                    self.save_trash();
                    self.status = Some("History cleared (Ctrl+Z to undo)".into());
                }
                "trash" => self.show_trash = true,
                "stats" => self.show_stats = true,
                "prune" => self.retention_prune(),
                "pause" => self.toggle_pause(),
                "lock" => {
                    if self.locked {
                        self.locked = false;
                        self.pin_input.clear();
                        self.status = Some("Unlocked".into());
                    } else {
                        self.lock_now(ctx);
                    }
                }
                "kill" => self.kill_switch(ctx),
                "quit" => ctx.send_viewport_cmd(egui::ViewportCommand::Close),
                _ => {}
            }
        }
        if let Ok(event) = GlobalHotKeyEvent::receiver().try_recv() {
            if let Some(hk) = &self.hotkey_toggle {
                if event.id() == hk.id() {
                    self.toggle_window(ctx);
                }
            }
            if let Some(hk) = &self.hotkey_pause {
                if event.id() == hk.id() {
                    if !self.locked {
                        self.toggle_pause();
                    }
                }
            }
            if let Some(hk) = &self.hotkey_queue {
                if event.id() == hk.id() {
                    if !self.locked {
                        self.queue_push();
                    }
                }
            }
            if let Some(hk) = &self.hotkey_paste {
                if event.id() == hk.id() {
                    if !self.locked {
                        self.queue_paste_next(ctx);
                    }
                }
            }
            if let Some(hk) = &self.hotkey_kill {
                if event.id() == hk.id() {
                    if !self.locked {
                        self.kill_switch(ctx);
                    }
                }
            }
            if let Some(hk) = &self.hotkey_lock {
                if event.id() == hk.id() {
                    if self.locked {
                        self.locked = false;
                        self.pin_input.clear();
                        self.status = Some("Unlocked".into());
                    } else {
                        self.lock_now(ctx);
                    }
                }
            }
        }

        if self.locked {
            self.lock_ui(ctx);
            ctx.request_repaint_after(Duration::from_millis(500));
            return;
        }

        if let Some(t) = self.pending_paste {
            if Instant::now() >= t {
                self.pending_paste = None;
                let title = focused_window_title().unwrap_or_default();
                let method = self
                    .settings
                    .paste_methods
                    .lines()
                    .filter_map(|l| {
                        let mut parts = l.splitn(2, '|');
                        let app = parts.next()?.trim().to_lowercase();
                        let m = parts.next()?.trim().to_string();
                        if app.is_empty() || m.is_empty() {
                            return None;
                        }
                        Some((app, m))
                    })
                    .find(|(app, _)| title.to_lowercase().contains(app))
                    .map(|(_, m)| m);
                let typed = method.as_deref() == Some("typed");
                if let Some(enigo) = &mut self.enigo {
                    if typed {
                        if let Ok(text) = self.clipboard.get_text() {
                            for c in text.chars() {
                                let _ = enigo.key(Key::Unicode(c), Direction::Click);
                            }
                        }
                    } else {
                        let _ = enigo.key(Key::Control, Direction::Press);
                        let _ = enigo.key(Key::Unicode('v'), Direction::Click);
                        let _ = enigo.key(Key::Control, Direction::Release);
                    }
                }
            }
        }

        self.poll_clipboard();
        if self.last_prune.elapsed() > Duration::from_secs(60) {
            self.last_prune = Instant::now();
            self.retention_prune();
        }

        let filtered = self.filtered();
        if let Some(i) = self.selected {
            if i >= filtered.len() {
                self.selected = None;
            }
        }

        let search_focused = ctx.memory(|m| m.focused() == Some(egui::Id::new("search")));
        let delete = ctx.input(|i| i.key_pressed(egui::Key::Delete));
        let esc = ctx.input(|i| i.key_pressed(egui::Key::Escape));

        if !search_focused {
            if ctx.input(|i| i.key_pressed(egui::Key::ArrowDown)) {
                let next = self.selected.map_or(0, |i| (i + 1).min(filtered.len().saturating_sub(1)));
                self.selected = Some(next);
            }
            if ctx.input(|i| i.key_pressed(egui::Key::ArrowUp)) {
                let prev = self.selected.map_or(0, |i| i.saturating_sub(1));
                self.selected = Some(prev);
            }
            if ctx.input(|i| i.key_pressed(egui::Key::Home)) {
                self.selected = if filtered.is_empty() { None } else { Some(0) };
            }
            if ctx.input(|i| i.key_pressed(egui::Key::End)) {
                self.selected = filtered.len().checked_sub(1);
            }
            if ctx.input(|i| i.key_pressed(egui::Key::Enter)) {
                if let Some(i) = self.selected {
                    self.copy_item(ctx, i);
                }
            }
            for d in 1..=9 {
                let key = [
                    egui::Key::Num1,
                    egui::Key::Num2,
                    egui::Key::Num3,
                    egui::Key::Num4,
                    egui::Key::Num5,
                    egui::Key::Num6,
                    egui::Key::Num7,
                    egui::Key::Num8,
                    egui::Key::Num9,
                ][d - 1];
                if ctx.input(|i| i.key_pressed(key)) {
                    self.copy_item(ctx, d - 1);
                    break;
                }
            }
        } else if ctx.input(|i| i.key_pressed(egui::Key::Enter)) {
            let q = self.filter.trim().to_lowercase();
            let ctrl = ctx.input(|i| i.modifiers.ctrl);
            if ctrl {
                if let Some(snip) = self
                    .snippets
                    .iter()
                    .find(|s| s.name.to_lowercase() == q || s.name.to_lowercase().starts_with(&q))
                {
                    self.copy_text(ctx, snip.text.clone());
                    self.status = Some("Snippet copied".into());
                }
            } else {
                if !q.is_empty() && !self.recent_searches.contains(&q) {
                    self.recent_searches.insert(0, q);
                    self.recent_searches.truncate(10);
                }
                if let Some(item) = filtered.first() {
                    if let Some(text) = &item.text {
                        self.copy_text(ctx, text.clone());
                    } else if let Some(img) = &item.image {
                        self.copy_image(img);
                        self.status = Some("Copied to clipboard".into());
                    } else if !item.files.is_empty() {
                        set_files_clipboard(&item.files);
                        self.status = Some("Files copied to clipboard".into());
                    }
                }
            }
        }
        if delete && !search_focused {
            self.delete_selected();
        }
        if esc {
            if self.filter.is_empty() {
                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            } else {
                self.filter.clear();
            }
        }
        if ctx.input(|i| i.key_pressed(egui::Key::F) && i.modifiers.ctrl) {
            ctx.memory_mut(|m| m.request_focus(egui::Id::new("search")));
        }
        if ctx.input(|i| i.key_pressed(egui::Key::S) && i.modifiers.ctrl) {
            self.show_settings = !self.show_settings;
        }
        if ctx.input(|i| i.key_pressed(egui::Key::P) && i.modifiers.ctrl && i.modifiers.shift) {
            self.show_palette = !self.show_palette;
            if self.show_palette {
                self.palette_filter.clear();
                ctx.memory_mut(|m| m.request_focus(egui::Id::new("palette_filter")));
            }
        }
        if ctx.input(|i| i.key_pressed(egui::Key::Z) && i.modifiers.ctrl) {
            self.undo_delete();
        }

        egui::TopBottomPanel::top("header").show(ctx, |ui| self.header_ui(ctx, ui));
        egui::TopBottomPanel::bottom("footer").show(ctx, |ui| self.footer_ui(ctx, ui));
        if self.show_grid {
            egui::CentralPanel::default().show(ctx, |ui| self.grid_ui(ctx, ui, &filtered));
        } else {
            egui::CentralPanel::default().show(ctx, |ui| self.list_ui(ctx, ui, &filtered));
        }

        self.settings_ui(ctx);
        self.snippets_ui(ctx);
        self.emoji_ui(ctx);
        self.stats_ui(ctx);
        self.viewer_ui(ctx);
        self.palette_ui(ctx);
        self.tag_dialog_ui(ctx);
        self.trash_ui(ctx);
        self.findreplace_ui(ctx);
        self.diff_ui(ctx);
        self.extract_ui(ctx);
        self.note_dialog_ui(ctx);

        if ctx.input(|i| i.viewport().close_requested()) {
            self.window_visible = false;
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        }

        let interval = if ctx.input(|i| i.viewport().focused.unwrap_or(false)) {
            Duration::from_millis(self.settings.poll_ms)
        } else {
            Duration::from_millis(2000)
        };
        ctx.request_repaint_after(interval);
    }
}

fn fnv1a(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in bytes {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}

static URL_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
static EMAIL_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
static CARD_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();

fn find_url(text: &str) -> Option<String> {
    let re = URL_RE.get_or_init(|| {
        Regex::new(r#"https?://[^\s<>"']+|www\.[^\s<>"']+"#).expect("url regex")
    });
    re.find(text).map(|m| {
        let u = m.as_str().to_string();
        if u.starts_with("www.") {
            format!("https://{}", u)
        } else {
            u
        }
    })
}

#[cfg(windows)]
fn open_url(url: &str) {
    let _ = std::process::Command::new("explorer").arg(url).spawn();
}

#[cfg(unix)]
fn open_url(url: &str) {
    let _ = std::process::Command::new("xdg-open")
        .arg(url)
        .spawn()
        .or_else(|_| std::process::Command::new("open").arg(url).spawn());
}

#[cfg(windows)]
fn reveal_path(path: &str) {
    let _ = std::process::Command::new("explorer")
        .arg(format!("/select,{}", path))
        .spawn();
}

#[cfg(unix)]
fn reveal_path(path: &str) {
    let p = std::path::Path::new(path);
    let dir = p.parent().unwrap_or(p);
    open_url(&dir.to_string_lossy());
}

fn urlencode(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{:02X}", b)),
        }
    }
    out
}

// ---------- New feature helpers ----------

fn fuzzy_match(needle: &str, hay: &str) -> bool {
    let needle: Vec<char> = needle.chars().map(|c| c.to_ascii_lowercase()).collect();
    if needle.is_empty() {
        return true;
    }
    let mut ni = 0usize;
    for c in hay.chars().map(|c| c.to_ascii_lowercase()) {
        if c == needle[ni] {
            ni += 1;
            if ni == needle.len() {
                return true;
            }
        }
    }
    false
}

fn simple_diff(a: &str, b: &str) -> String {
    let la: Vec<&str> = a.lines().collect();
    let lb: Vec<&str> = b.lines().collect();
    let (n, m) = (la.len(), lb.len());
    let mut dp = vec![vec![0usize; m + 1]; n + 1];
    for i in (0..n).rev() {
        for j in (0..m).rev() {
            dp[i][j] = if la[i] == lb[j] {
                dp[i + 1][j + 1] + 1
            } else {
                dp[i + 1][j].max(dp[i][j + 1])
            };
        }
    }
    let mut out = String::new();
    let (mut i, mut j) = (0usize, 0usize);
    while i < n && j < m {
        if la[i] == lb[j] {
            out.push_str("  ");
            out.push_str(la[i]);
            out.push('\n');
            i += 1;
            j += 1;
        } else if dp[i + 1][j] >= dp[i][j + 1] {
            out.push_str("- ");
            out.push_str(la[i]);
            out.push('\n');
            i += 1;
        } else {
            out.push_str("+ ");
            out.push_str(lb[j]);
            out.push('\n');
            j += 1;
        }
    }
    while i < n {
        out.push_str("- ");
        out.push_str(la[i]);
        out.push('\n');
        i += 1;
    }
    while j < m {
        out.push_str("+ ");
        out.push_str(lb[j]);
        out.push('\n');
        j += 1;
    }
    out
}

fn unique_keep_order(items: &[String]) -> Vec<String> {
    let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
    items
        .iter()
        .filter(|s| seen.insert(s.to_lowercase()))
        .cloned()
        .collect()
}

fn extract_urls(text: &str) -> Vec<String> {
    let re = Regex::new(r#"https?://[^\s<>"']+|www\.[^\s<>"']+"#).expect("url extract regex");
    unique_keep_order(
        &re.find_iter(text)
            .map(|m| {
                let u = m.as_str().to_string();
                if u.starts_with("www.") {
                    format!("https://{}", u)
                } else {
                    u
                }
            })
            .collect::<Vec<_>>(),
    )
}

fn extract_emails(text: &str) -> Vec<String> {
    let re = Regex::new(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}").expect("email extract regex");
    unique_keep_order(
        &re.find_iter(text)
            .map(|m| m.as_str().to_string())
            .collect::<Vec<_>>(),
    )
}

fn extract_ips(text: &str) -> Vec<String> {
    let re = Regex::new(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b").expect("ip extract regex");
    unique_keep_order(
        &re.find_iter(text)
            .map(|m| m.as_str().to_string())
            .filter(|s| s.split('.').all(|o| o.parse::<u8>().is_ok()))
            .collect::<Vec<_>>(),
    )
}

fn extract_phones(text: &str) -> Vec<String> {
    let re = Regex::new(r"(?:\+?\d[\d\s().-]{6,}\d)").expect("phone extract regex");
    unique_keep_order(
        &re.find_iter(text)
            .map(|m| m.as_str().trim().to_string())
            .filter(|s| {
                let digits: usize = s.chars().filter(|c| c.is_ascii_digit()).count();
                (7..=15).contains(&digits)
            })
            .collect::<Vec<_>>(),
    )
}

fn uuid_v4() -> String {
    let mut b = [0u8; 16];
    rand::thread_rng().fill(&mut b);
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    format!(
        "{:02x}{:02x}{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}{:02x}{:02x}{:02x}{:02x}",
        b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7], b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]
    )
}

fn random_password(len: usize, upper: bool, digits: bool, symbols: bool) -> String {
    let mut pool = "abcdefghijklmnopqrstuvwxyz".to_string();
    if upper {
        pool.push_str("ABCDEFGHIJKLMNOPQRSTUVWXYZ");
    }
    if digits {
        pool.push_str("0123456789");
    }
    if symbols {
        pool.push_str("!@#$%^&*()-_=+[]{};:,.<>?");
    }
    if pool.is_empty() {
        pool.push_str("abcdefghijklmnopqrstuvwxyz");
    }
    let mut rng = rand::thread_rng();
    (0..len)
        .map(|_| pool.as_bytes()[rng.gen_range(0..pool.len())] as char)
        .collect()
}

fn notify(title: &str, body: &str) {
    let mut n = notify_rust::Notification::new();
    n.appname("Clipboard History");
    n.summary(title);
    n.body(body);
    n.timeout(notify_rust::Timeout::Milliseconds(2500));
    let _ = n.show();
}

fn qr_png(text: &str) -> Option<Vec<u8>> {
    let code = qrcode::QrCode::new(text.as_bytes()).ok()?;
    let img = code
        .render::<image::Luma<u8>>()
        .min_dimensions(8, 8)
        .quiet_zone(true)
        .build();
    let mut c = std::io::Cursor::new(Vec::new());
    img.write_to(&mut c, image::ImageFormat::Png).ok()?;
    Some(c.into_inner())
}

fn qr_decode(png: &[u8]) -> Option<String> {
    let img = image::load_from_memory(png).ok()?.to_luma8();
    let (w, h) = (img.width() as usize, img.height() as usize);
    let buf = img.into_raw();
    let mut prep = rqrr::PreparedImage::prepare_from_greyscale(w, h, |x, y| buf[y * w + x]);
    let grids = prep.detect_grids();
    let (_, data) = grids.first()?.decode().ok()?;
    Some(data)
}

fn ocr_image(png: &[u8], cmd: &str) -> Option<String> {
    let tmp = std::env::temp_dir().join(format!("ch_ocr_{}_{}.png", std::process::id(), rand::random::<u32>()));
    fs::write(&tmp, png).ok()?;
    let out = std::process::Command::new(cmd).arg(&tmp).arg("stdout").output().ok();
    let _ = fs::remove_file(&tmp);
    let out = out?;
    let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if s.is_empty() { None } else { Some(s) }
}

fn hash_of(text: &str, algo: &str) -> String {
    use sha2::Digest;
    match algo {
        "md5" => {
            let mut h = md5::Md5::new();
            h.update(text.as_bytes());
            format!("{:x}", h.finalize())
        }
        "sha1" => {
            let mut h = sha1::Sha1::new();
            h.update(text.as_bytes());
            format!("{:x}", h.finalize())
        }
        _ => {
            let mut h = sha2::Sha256::new();
            h.update(text.as_bytes());
            format!("{:x}", h.finalize())
        }
    }
}

#[cfg(windows)]
mod winclip {
    use windows::Win32::Foundation::{HANDLE, HGLOBAL};
    use windows::Win32::System::DataExchange::{
        CloseClipboard, EmptyClipboard, GetClipboardData, OpenClipboard, RegisterClipboardFormatW,
        SetClipboardData,
    };
    use windows::Win32::System::Memory::{GlobalAlloc, GlobalLock, GlobalUnlock, GHND};
    use windows::Win32::UI::Shell::DROPFILES;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GlobalFree(h: *mut core::ffi::c_void) -> *mut core::ffi::c_void;
    }

    const CF_HDROP: u32 = 15;

    pub fn get_files() -> Option<Vec<String>> {
        unsafe {
            if OpenClipboard(None).is_err() {
                return None;
            }
            let res = (|| {
                let h: HANDLE = GetClipboardData(CF_HDROP).ok()?;
                let ptr = GlobalLock(HGLOBAL(h.0)) as *const u8;
                if ptr.is_null() {
                    return None;
                }
                let df = std::ptr::read(ptr as *const DROPFILES);
                let wide = df.fWide.as_bool();
                let base = ptr.add(df.pFiles as usize);
                let mut out: Vec<String> = Vec::new();
                let mut i = 0usize;
                loop {
                    if wide {
                        let mut chars: Vec<u16> = Vec::new();
                        let mut j = 0usize;
                        loop {
                            let c = (base.add(i + j * 2) as *const u16).read();
                            if c == 0 {
                                break;
                            }
                            chars.push(c);
                            j += 1;
                        }
                        if chars.is_empty() {
                            break;
                        }
                        out.push(String::from_utf16_lossy(&chars));
                        i += (j + 1) * 2;
                    } else {
                        let mut chars: Vec<u8> = Vec::new();
                        let mut j = 0usize;
                        loop {
                            let c = (base.add(i + j) as *const u8).read();
                            if c == 0 {
                                break;
                            }
                            chars.push(c);
                            j += 1;
                        }
                        if chars.is_empty() {
                            break;
                        }
                        out.push(String::from_utf8_lossy(&chars).into_owned());
                        i += j + 1;
                    }
                }
                let _ = GlobalUnlock(HGLOBAL(h.0));
                if out.is_empty() { None } else { Some(out) }
            })();
            let _ = CloseClipboard();
            res
        }
    }

    pub fn set_files(paths: &[String]) -> bool {
        unsafe {
            if OpenClipboard(None).is_err() {
                return false;
            }
            let ok = (|| {
                EmptyClipboard().ok()?;
                let mut wide: Vec<u16> = Vec::new();
                for p in paths {
                    wide.extend(p.encode_utf16());
                    wide.push(0);
                }
                wide.push(0);
                let total = 20 + wide.len() * 2;
                let mem: HGLOBAL = GlobalAlloc(GHND, total).ok()?;
                let ptr = GlobalLock(mem) as *mut u8;
                if ptr.is_null() {
                    let _ = GlobalFree(mem.0);
                    return None;
                }
                let df = DROPFILES {
                    pFiles: 20,
                    pt: std::mem::zeroed(),
                    fNC: false.into(),
                    fWide: true.into(),
                };
                std::ptr::copy_nonoverlapping(&df as *const DROPFILES as *const u8, ptr, 20);
                for (i, w) in wide.iter().enumerate() {
                    (ptr.add(20 + i * 2) as *mut u16).write(*w);
                }
                let _ = GlobalUnlock(mem);
                if SetClipboardData(CF_HDROP, HANDLE(ptr as *mut core::ffi::c_void)).is_err() {
                    let _ = GlobalFree(ptr as *mut core::ffi::c_void);
                    return None;
                }
                Some(())
            })();
            let _ = CloseClipboard();
            ok.is_some()
        }
    }

    pub fn get_html() -> Option<String> {
        unsafe {
            let fmt = RegisterClipboardFormatW(windows::core::w!("HTML Format"));
            if OpenClipboard(None).is_err() {
                return None;
            }
            let res = (|| {
                let h: HANDLE = GetClipboardData(fmt).ok()?;
                let ptr = GlobalLock(HGLOBAL(h.0)) as *const u8;
                if ptr.is_null() {
                    return None;
                }
                let mut len = 0usize;
                while ptr.add(len).read() != 0 {
                    len += 1;
                }
                let s = String::from_utf8_lossy(std::slice::from_raw_parts(ptr, len)).into_owned();
                let _ = GlobalUnlock(HGLOBAL(h.0));
                parse_cf_html(&s)
            })();
            let _ = CloseClipboard();
            res
        }
    }

    fn parse_cf_html(s: &str) -> Option<String> {
        let field = |name: &str| -> Option<usize> {
            s.split(|c: char| c == '\r' || c == '\n')
                .find(|l| l.starts_with(name))
                .and_then(|l| l[name.len()..].trim().parse().ok())
        };
        let start = field("StartFragment").or_else(|| field("StartHTML"))?;
        let end = field("EndFragment").or_else(|| field("EndHTML"))?;
        if start >= end || end > s.len() {
            return None;
        }
        let html = &s[start..end];
        if html.trim().is_empty() {
            None
        } else {
            Some(html.to_string())
        }
    }
}

#[cfg(not(windows))]
mod winclip {
    pub fn get_files() -> Option<Vec<String>> {
        None
    }
    pub fn set_files(_paths: &[String]) -> bool {
        false
    }
    pub fn get_html() -> Option<String> {
        None
    }
}

fn set_files_clipboard(paths: &[String]) -> bool {
    winclip::set_files(paths)
}

fn get_files_clipboard() -> Option<Vec<String>> {
    winclip::get_files()
}

fn get_html_clipboard() -> Option<String> {
    winclip::get_html()
}

fn render_markdown(ui: &mut egui::Ui, text: &str) {
    let re = Regex::new(r"(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*|\[[^\[\]\n]+\]\([^()\n]+\))").expect("md inline regex");
    let mut in_code = false;
    let mut code_buf: Vec<String> = Vec::new();
    for raw in text.split('\n') {
        let line = raw.trim_end();
        if line.trim_start().starts_with("```") {
            if in_code {
                let code = code_buf.join("\n");
                egui::Frame::group(ui.style()).show(ui, |ui| {
                    ui.add(
                        egui::Label::new(
                            egui::RichText::new(code).monospace().small(),
                        )
                        .wrap(),
                    );
                });
                code_buf.clear();
                in_code = false;
            } else {
                in_code = true;
            }
            continue;
        }
        if in_code {
            code_buf.push(line.to_string());
            continue;
        }
        let trimmed = line.trim_start();
        if let Some(h) = trimmed.strip_prefix('#') {
            let level = h.chars().take_while(|c| *c == '#').count().min(4) + 1;
            let body = trimmed.trim_start_matches('#').trim();
            let size = [18.0, 16.0, 14.5, 13.5, 13.0][(level - 1).min(4)];
            ui.add(egui::Label::new(
                egui::RichText::new(body).size(size).strong(),
            ));
            continue;
        }
        if let Some(q) = trimmed.strip_prefix("> ") {
            ui.add(
                egui::Label::new(
                    egui::RichText::new(q.to_string()).italics().weak(),
                )
                .wrap(),
            );
            continue;
        }
        let (bullet, body) = if trimmed.starts_with("- ") || trimmed.starts_with("* ") {
            (true, trimmed.trim_start_matches(['-', '*', ' ']).to_string())
        } else if trimmed.starts_with("1. ") || trimmed.starts_with("2. ") {
            (true, trimmed.trim_start_matches(|c: char| c.is_ascii_digit() || c == '.' || c == ' ').to_string())
        } else {
            (false, line.to_string())
        };
        ui.horizontal(|ui| {
            if bullet {
                ui.label(egui::RichText::new("•").weak());
            }
            let mut rest = body.as_str();
            let mut segments: Vec<(String, &'static str)> = Vec::new();
            while !rest.is_empty() {
                if let Some(m) = re.find(rest) {
                    if m.start() > 0 {
                        segments.push((rest[..m.start()].to_string(), "plain"));
                    }
                    let tok = &rest[m.start()..m.end()];
                    if tok.starts_with("**") {
                        segments.push((tok[2..tok.len() - 2].to_string(), "strong"));
                    } else if tok.starts_with('`') {
                        segments.push((tok[1..tok.len() - 1].to_string(), "code"));
                    } else if tok.starts_with('*') {
                        segments.push((tok[1..tok.len() - 1].to_string(), "italic"));
                    } else if let Some(open) = tok.find("](") {
                        segments.push((tok[1..open].to_string(), "link"));
                        segments.push((format!(" ({})", &tok[open + 2..tok.len() - 1]), "muted"));
                    } else {
                        segments.push((tok.to_string(), "plain"));
                    }
                    rest = &rest[m.end()..];
                } else {
                    if !rest.is_empty() {
                        segments.push((rest.to_string(), "plain"));
                    }
                    break;
                }
            }
            for (text, style) in segments {
                let rt = match style {
                    "strong" => egui::RichText::new(text).strong(),
                    "code" => egui::RichText::new(text).monospace(),
                    "italic" => egui::RichText::new(text).italics(),
                    "link" => egui::RichText::new(text).underline().color(ui.visuals().hyperlink_color),
                    "muted" => egui::RichText::new(text).small().weak(),
                    _ => egui::RichText::new(text),
                };
                ui.label(rt);
            }
        });
        if bullet {
            ui.add_space(2.0);
        }
    }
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
            rand::thread_rng().fill(&mut key);
            let hexkey = hex::encode(key);
            entry.set_password(&hexkey).ok()?;
            Some(key)
        }
        Err(_) => None,
    }
}

fn encrypt_bytes(bytes: &[u8], key: &[u8; 32]) -> Vec<u8> {
    let cipher = Aes256Gcm::new_from_slice(key).expect("invalid key length");
    let mut nonce = [0u8; 12];
    rand::thread_rng().fill(&mut nonce);
    let ct = cipher
        .encrypt(Nonce::from_slice(&nonce), bytes)
        .expect("encryption failed");
    let mut out = Vec::with_capacity(12 + ct.len());
    out.extend_from_slice(&nonce);
    out.extend_from_slice(&ct);
    out
}

fn decrypt_bytes(data: &[u8], key: &[u8; 32]) -> Option<Vec<u8>> {
    if data.len() < 12 {
        return None;
    }
    let cipher = Aes256Gcm::new_from_slice(key).expect("invalid key length");
    cipher.decrypt(Nonce::from_slice(&data[..12]), &data[12..]).ok()
}

fn autostart_exe() -> Option<PathBuf> {
    std::env::current_exe().ok()
}

#[cfg(windows)]
fn autostart_registry_key() -> &'static str {
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
}

#[cfg(windows)]
fn set_autostart(enabled: bool) {
    let Some(exe) = autostart_exe() else { return };
    if enabled {
        let _ = std::process::Command::new("reg")
            .args([
                "add",
                autostart_registry_key(),
                "/v",
                "ClipboardHistory",
                "/t",
                "REG_SZ",
                "/d",
                &format!("\"{}\"", exe.display()),
                "/f",
            ])
            .status();
    } else {
        let _ = std::process::Command::new("reg")
            .args(["delete", autostart_registry_key(), "/v", "ClipboardHistory", "/f"])
            .status();
    }
}

#[cfg(unix)]
fn set_autostart(enabled: bool) {
    let dir = dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("autostart");
    let file = dir.join("clipboard-history.desktop");
    if enabled {
        let Some(exe) = autostart_exe() else { return };
        let _ = fs::create_dir_all(&dir);
        let content = format!(
            "[Desktop Entry]\nType=Application\nName=Clipboard History\nExec={}\nX-GNOME-Autostart-enabled=true\n",
            exe.display()
        );
        let _ = fs::write(&file, content);
    } else {
        let _ = fs::remove_file(&file);
    }
}

#[cfg(windows)]
fn focused_window_title() -> Option<String> {
    use windows::Win32::UI::WindowsAndMessaging::{GetForegroundWindow, GetWindowTextW};
    unsafe {
        let hwnd = GetForegroundWindow();
        if hwnd.is_invalid() {
            return None;
        }
        let mut buf = [0u16; 512];
        let n = GetWindowTextW(hwnd, &mut buf);
        if n == 0 {
            None
        } else {
            Some(String::from_utf16_lossy(&buf[..n as usize]))
        }
    }
}

#[cfg(not(windows))]
fn focused_window_title() -> Option<String> {
    None
}

#[cfg(windows)]
fn speak_text(text: &str) {
    use base64::Engine;
    let t: String = text.chars().take(500).collect();
    let b64 = base64::engine::general_purpose::STANDARD.encode(t.as_bytes());
    let script = format!(
        "Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')))"
    );
    let _ = std::process::Command::new("powershell")
        .args(["-NoProfile", "-Command", &script])
        .spawn();
}

#[cfg(unix)]
fn speak_text(text: &str) {
    let t: String = text.chars().take(500).collect();
    let _ = std::process::Command::new("espeak-ng")
        .arg(&t)
        .spawn()
        .or_else(|_| std::process::Command::new("espeak").arg(&t).spawn());
}

fn tray_icon_glyph() -> Icon {
    let size = 32usize;
    let mut px = vec![0u8; size * size * 4];
    let mut set = |x: usize, y: usize, r: u8, g: u8, b: u8, a: u8| {
        let i = (y * size + x) * 4;
        px[i] = r;
        px[i + 1] = g;
        px[i + 2] = b;
        px[i + 3] = a;
    };
    for y in 0..size {
        for x in 0..size {
            set(x, y, 24, 26, 32, 255);
        }
    }
    for y in 9..=27 {
        for x in 6..=25 {
            set(x, y, 240, 244, 250, 255);
        }
    }
    for y in 11..=25 {
        for x in 8..=23 {
            set(x, y, 24, 26, 32, 255);
        }
    }
    for y in 5..=10 {
        for x in 13..=18 {
            set(x, y, 240, 244, 250, 255);
        }
    }
    for y in [15, 20] {
        for x in 9..=22 {
            set(x, y, 240, 244, 250, 255);
        }
    }
    Icon::from_rgba(px, size as u32, size as u32).expect("tray icon")
}

fn main() -> eframe::Result<()> {
    #[cfg(target_os = "linux")]
    {
        if !single_instance_guard() {
            return Ok(());
        }
    }
    #[cfg(target_os = "linux")]
    let _ = gtk::init();

    let tray = std::panic::catch_unwind(|| {
        let tray = TrayIconBuilder::new()
            .with_icon(tray_icon_glyph())
            .with_tooltip("Clipboard History")
            .with_menu(Box::new(build_menu()))
            .build()
            .expect("failed to create tray icon");
        let _ = Box::leak(Box::new(tray));
    });
    if tray.is_err() {
        eprintln!(
            "warning: system tray unavailable (missing libappindicator/ayatana?) — continuing without tray; use {} to show the window",
            TOGGLE_HOTKEY
        );
    }

    let data_dir = App::data_dir();
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("Clipboard History")
            .with_inner_size([520.0, 420.0])
            .with_min_inner_size([360.0, 260.0]),
        persistence_path: Some(data_dir.join("egui_state.ron")),
        ..Default::default()
    };

    let hotkeys = [
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyV),
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyP),
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyC),
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyQ),
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::Backspace),
        HotKey::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyL),
    ];

    eframe::run_native(
        "clipboard-history",
        options,
        Box::new(move |cc| Ok(Box::new(App::new(cc, hotkeys)))),
    )
}

fn build_menu() -> Menu {
    let menu = Menu::new();
    let show = MenuItem::with_id(
        "toggle",
        "Show / Hide",
        true,
        Some(Accelerator::new(Some(AccMods::META | AccMods::SHIFT), AccCode::KeyV)),
    );
    let pause = MenuItem::with_id(
        "pause",
        "Pause recording",
        true,
        Some(Accelerator::new(Some(AccMods::META | AccMods::SHIFT), AccCode::KeyP)),
    );
    let prune = MenuItem::with_id("prune", "Clear old items", true, None);
    let clear = MenuItem::with_id("clear", "Clear history", true, None);
    let trash = MenuItem::with_id("trash", "Open trash", true, None);
    let stats = MenuItem::with_id("stats", "Show statistics", true, None);
    let kill = MenuItem::with_id("kill", "Kill switch (clear everything)", true, None);
    let lock = MenuItem::with_id("lock", "Lock (pause recording)", true, None);
    let quit = MenuItem::with_id("quit", "Quit", true, None);
    let _ = menu.append_items(&[&show, &pause, &lock, &prune, &clear, &trash, &stats, &kill, &quit]);
    menu
}
