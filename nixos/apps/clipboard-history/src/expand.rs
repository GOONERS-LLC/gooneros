#![cfg(windows)]
#![allow(clippy::missing_safety_doc)]

use std::collections::VecDeque;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use enigo::{Direction, Enigo, Key, Keyboard, Settings as EnigoSettings};
use windows::Win32::Foundation::{LPARAM, LRESULT, WPARAM};
use windows::Win32::System::Threading::GetCurrentThreadId;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetKeyboardState, ToUnicode};
use windows::Win32::UI::WindowsAndMessaging::{
    CallNextHookEx, DispatchMessageW, HHOOK, PeekMessageW, SetWindowsHookExW, TranslateMessage,
    UnhookWindowsHookEx, KBDLLHOOKSTRUCT, MSG, PM_REMOVE, WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN,
    WM_SYSKEYUP, WH_KEYBOARD_LL,
};

pub static TRIGGER: Mutex<String> = Mutex::new(String::new());
pub static SNIPPETS: Mutex<Vec<(String, String)>> = Mutex::new(Vec::new());
pub static TYPING: AtomicBool = AtomicBool::new(false);
static ENABLED: AtomicBool = AtomicBool::new(false);
static STOP: AtomicBool = AtomicBool::new(false);
static THREAD_ID: Mutex<Option<u32>> = Mutex::new(None);

static TYPED_CHARS: Mutex<VecDeque<char>> = Mutex::new(VecDeque::new());
static SWALLOWED_VK: Mutex<Option<u32>> = Mutex::new(None);

pub fn start() {
    if THREAD_ID.lock().map(|t| t.is_some()).unwrap_or(true) {
        return;
    }
    STOP.store(false, Ordering::Relaxed);
    std::thread::spawn(|| {
        unsafe {
            let hook = SetWindowsHookExW(WH_KEYBOARD_LL, Some(hook_proc), None, 0);
            let Ok(hook) = hook else {
                ENABLED.store(false, Ordering::Relaxed);
                return;
            };
            ENABLED.store(true, Ordering::Relaxed);
            if let Ok(mut t) = THREAD_ID.lock() {
                *t = Some(GetCurrentThreadId());
            }
            let mut msg = MSG::default();
            while !STOP.load(Ordering::Relaxed) {
                while PeekMessageW(&mut msg, None, 0, 0, PM_REMOVE).as_bool() {
                    let _ = TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
            let _ = UnhookWindowsHookEx(hook);
            ENABLED.store(false, Ordering::Relaxed);
            if let Ok(mut t) = THREAD_ID.lock() {
                *t = None;
            }
        }
    });
}

pub fn stop() {
    STOP.store(true, Ordering::Relaxed);
}

unsafe extern "system" fn hook_proc(ncode: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    unsafe {
    if ncode >= 0 && ENABLED.load(Ordering::Relaxed) && !TYPING.load(Ordering::Relaxed) {
        let info = &*(lparam.0 as *const KBDLLHOOKSTRUCT);
        let is_down = wparam.0 as u32 == WM_KEYDOWN || wparam.0 as u32 == WM_SYSKEYDOWN;
        let is_up = wparam.0 as u32 == WM_KEYUP || wparam.0 as u32 == WM_SYSKEYUP;
        if is_down {
            let mut swallowed = false;
            if info.vkCode >= 32 && info.vkCode != 255 {
                let mut kbd = [0u8; 256];
                let _ = GetKeyboardState(&mut kbd);
                let mut buf = [0u16; 8];
                let n = ToUnicode(info.vkCode, info.scanCode, Some(&kbd), &mut buf, 0);
                let mut chars: Vec<char> = Vec::new();
                for i in 0..n.max(0) as usize {
                    chars.push(char::from_u32(buf[i] as u32).unwrap_or(' '));
                }
                if !chars.is_empty() {
                    let mut typed = TYPED_CHARS.lock().unwrap();
                    typed.extend(chars);
                    while typed.len() > 128 {
                        typed.pop_front();
                    }
                    let trigger: String = TRIGGER.lock().unwrap().clone();
                    if !trigger.is_empty() {
                        if let Some(&tc) = typed.back() {
                            if tc.to_string() == trigger {
                                let mut name: String = String::new();
                                let mut vec: Vec<char> = typed.iter().copied().collect();
                                vec.pop();
                                for c in vec.iter().rev() {
                                    if c.is_whitespace() || *c == ';' || *c == ',' || *c == '.' || *c == '(' {
                                        break;
                                    }
                                    name.push(*c);
                                }
                                let name: String = name.chars().rev().collect();
                                if !name.is_empty() {
                                    let snippets = SNIPPETS.lock().unwrap().clone();
                                    let mut best: Option<(String, String)> = None;
                                    for (sn, st) in &snippets {
                                        if sn.len() > best.as_ref().map(|b| b.0.len()).unwrap_or(0)
                                            && name.eq_ignore_ascii_case(sn)
                                        {
                                            best = Some((sn.clone(), st.clone()));
                                        }
                                    }
                                    if let Some((_, text)) = best {
                                        // swallow this key event (the trigger char)
                                        swallowed = true;
                                        // swallow the upcoming keyup for this key
                                        if let Ok(mut sw) = SWALLOWED_VK.lock() {
                                            *sw = Some(info.vkCode);
                                        }
                                        // undo the typed name
                                        let mut enigo = Enigo::new(&EnigoSettings::default()).ok();
                                        if let Some(e) = &mut enigo {
                                            TYPING.store(true, Ordering::Relaxed);
                                            for _ in 0..name.chars().count() {
                                                let _ = e.key(Key::Backspace, Direction::Click);
                                                std::thread::sleep(std::time::Duration::from_millis(10));
                                            }
                                            for c in text.chars() {
                                                let _ = e.key(Key::Unicode(c), Direction::Click);
                                                std::thread::sleep(std::time::Duration::from_millis(8));
                                            }
                                            TYPING.store(false, Ordering::Relaxed);
                                        }
                                        // clear typed history so the expansion can't retrigger
                                        let mut typed = TYPED_CHARS.lock().unwrap();
                                        typed.clear();
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if swallowed {
                return LRESULT(1);
            }
        } else if is_up {
            if let Ok(mut sw) = SWALLOWED_VK.lock() {
                if sw.take() == Some(info.vkCode) {
                    return LRESULT(1);
                }
            }
        }
    }
    CallNextHookEx(HHOOK::default(), ncode, wparam, lparam)
    }
}
