//! Explicit background mode. The normal window close still exits the app.
//! Hide the window only after Explorer confirms the tray icon was added.
use crate::AppWindow;
use slint::ComponentHandle;

#[cfg(windows)]
mod native {
    use super::*;
    use slint::winit_030::WinitWindowAccessor;
    use std::ptr::{null, null_mut};
    use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
    use windows_sys::Win32::{
        Foundation::{HWND, LPARAM, LRESULT, POINT, WPARAM},
        System::LibraryLoader::GetModuleHandleW,
        UI::{Shell::*, WindowsAndMessaging::*},
    };
    static RUNNING: AtomicBool = AtomicBool::new(false);
    static EXPLORER_RESTART: AtomicU32 = AtomicU32::new(0);
    const CLICK: u32 = WM_APP + 24;
    const CLASS: &str = "SiegeStudio.FixtureWorker.TrayWindow.3";
    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain([0]).collect()
    }

    pub fn restore_existing() -> bool {
        unsafe {
            let window = FindWindowW(wide(CLASS).as_ptr(), null());
            !window.is_null() && PostMessageW(window, WM_CLOSE, 0, 0) != 0
        }
    }

    unsafe extern "system" fn handle(hwnd: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
        if msg == WM_CLOSE || (msg != 0 && msg == EXPLORER_RESTART.load(Ordering::Acquire)) {
            PostQuitMessage(0);
            return 0;
        }
        if msg == CLICK {
            match l as u32 {
                WM_LBUTTONUP => PostQuitMessage(0),
                WM_RBUTTONUP => {
                    let menu = CreatePopupMenu();
                    if menu.is_null() {
                        PostQuitMessage(0);
                        return 0;
                    }
                    AppendMenuW(menu, MF_STRING, 1, wide("Open Siege Studio").as_ptr());
                    AppendMenuW(menu, MF_SEPARATOR, 0, null());
                    AppendMenuW(menu, MF_STRING, 2, wide("Quit Siege Studio").as_ptr());
                    let mut pos: POINT = std::mem::zeroed();
                    GetCursorPos(&mut pos);
                    SetForegroundWindow(hwnd);
                    let selected = TrackPopupMenu(
                        menu,
                        TPM_RETURNCMD | TPM_RIGHTBUTTON,
                        pos.x,
                        pos.y,
                        0,
                        hwnd,
                        null(),
                    );
                    DestroyMenu(menu);
                    if selected == 1 {
                        PostQuitMessage(0)
                    }
                    if selected == 2 {
                        PostQuitMessage(1)
                    }
                }
                _ => {}
            }
            return 0;
        }
        DefWindowProcW(hwnd, msg, w, l)
    }

    fn pixels() -> Option<Vec<u8>> {
        let mut icon = image::load_from_memory(include_bytes!("../assets/siege_logo.png"))
            .ok()?
            .resize_exact(32, 32, image::imageops::FilterType::Lanczos3)
            .to_rgba8()
            .into_raw();
        for p in icon.chunks_exact_mut(4) {
            p.swap(0, 2);
            let alpha = p[3] as u16;
            for k in &mut p[..3] {
                *k = (*k as u16 * alpha / 255) as u8;
            }
        }
        Some(icon)
    }

    unsafe fn wait(weak: slint::Weak<AppWindow>) -> Option<bool> {
        let class = wide(CLASS);
        let module = GetModuleHandleW(null());
        let wc = WNDCLASSW {
            lpfnWndProc: Some(handle),
            hInstance: module,
            lpszClassName: class.as_ptr(),
            ..std::mem::zeroed()
        };
        if RegisterClassW(&wc) == 0 {
            return None;
        }
        EXPLORER_RESTART.store(
            RegisterWindowMessageW(wide("TaskbarCreated").as_ptr()),
            Ordering::Release,
        );
        let window = CreateWindowExW(
            0,
            class.as_ptr(),
            class.as_ptr(),
            0,
            0,
            0,
            0,
            0,
            null_mut(),
            null_mut(),
            module,
            null(),
        );
        if window.is_null() {
            UnregisterClassW(class.as_ptr(), module);
            return None;
        }
        let icon = pixels()
            .map(|rgba| CreateIcon(module, 32, 32, 1, 32, [0_u8; 128].as_ptr(), rgba.as_ptr()))
            .unwrap_or(null_mut());
        let mut data: NOTIFYICONDATAW = std::mem::zeroed();
        data.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
        data.hWnd = window;
        data.uID = 1;
        data.uFlags = NIF_ICON | NIF_TIP | NIF_MESSAGE;
        data.uCallbackMessage = CLICK;
        data.hIcon = if icon.is_null() {
            LoadIconW(null_mut(), IDI_APPLICATION)
        } else {
            icon
        };
        for (c, v) in data.szTip.iter_mut().zip("Siege Studio".encode_utf16()) {
            *c = v;
        }
        let result = if Shell_NotifyIconW(NIM_ADD, &data) != 0 {
            let ui = weak.clone();
            let restore = window as usize;
            let _ = slint::invoke_from_event_loop(move || {
                let hidden = ui.upgrade().and_then(|u| {
                    u.set_queue_open(false);
                    if u.global::<crate::AuditState>().get_playing() {
                        u.global::<crate::AuditState>()
                            .invoke_command("play".into(), 0);
                    }
                    u.window().with_winit_window(|w| w.set_visible(false))
                });
                if hidden.is_none() {
                    PostMessageW(restore as HWND, WM_CLOSE, 0, 0);
                }
            });
            let mut msg: MSG = std::mem::zeroed();
            while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
            Shell_NotifyIconW(NIM_DELETE, &data);
            Some(msg.message == WM_QUIT && msg.wParam == 1)
        } else {
            None
        };
        if !icon.is_null() {
            DestroyIcon(icon);
        }
        DestroyWindow(window);
        UnregisterClassW(class.as_ptr(), module);
        result
    }

    pub fn start(weak: slint::Weak<AppWindow>) {
        if RUNNING.swap(true, Ordering::AcqRel) {
            return;
        }
        std::thread::spawn(move || {
            let status = unsafe { wait(weak.clone()) };
            RUNNING.store(false, Ordering::Release);
            let _ = slint::invoke_from_event_loop(move || {
                if status == Some(true) {
                    let _ = slint::quit_event_loop();
                    return;
                }
                if let Some(u) = weak.upgrade() {
                    u.window().with_winit_window(|w| {
                        w.set_visible(true);
                        w.set_minimized(false);
                        w.focus_window();
                    });
                    if status.is_none() {
                        u.set_status_text("Background mode unavailable".into())
                    }
                }
            });
        });
    }
}
#[cfg(windows)]
pub use native::restore_existing;
#[cfg(not(windows))]
pub fn restore_existing() -> bool {
    false
}

pub fn install(u: &AppWindow) {
    let weak = u.as_weak();
    u.on_background_mode(move || {
        #[cfg(windows)]
        native::start(weak.clone());
        #[cfg(not(windows))]
        if let Some(u) = weak.upgrade() {
            u.set_status_text("Background mode requires Windows".into());
        }
    });
}
