import asyncio
import websockets
import json
import base64
import os
import pystray
import threading
import secrets 
import hashlib
import wmi
from PIL import Image, ImageDraw, ImageTk
import win32print
import win32api
import win32con
import tkinter as tk
from tkinter import messagebox, ttk
from cryptography.fernet import Fernet

LOCAL_PORT = 8765
LICENSE_FILENAME = "license.key"
running = True
client_connected = False  

CONFIG_FILENAME = "qdoc_config.json"
LOGO_FILENAME = "logo.png"         
WINDOW_ICON_FILENAME = "logo.png"    
USER_PREFERRED_PRINTER = None
MAX_PAYLOAD_SIZE_BYTES = 35 * 1024 * 1024  

root_window = None
dashboard_app = None
tray_icon = None

def get_machine_fingerprint():
    try:
        c = wmi.WMI()
        for board in c.Win32_BaseBoard():
            serial = str(board.SerialNumber).strip()
            if serial and "to be filled" not in serial.lower() and "none" != serial.lower():
                return serial
    except Exception:
        pass
        
    
    fallback_user = os.environ.get("USERNAME", "DEFAULT_USER")
    return f"FALLBACK_ID_2026_{fallback_user}" 

def check_license_or_die():

    MASTER_KEY = b"Your-Master-Key" 
    
    if not os.path.exists(LICENSE_FILENAME):
        win32api.MessageBox(
            0, 
            "Initialization Error.\n\nRequired core configuration component 'license.key' is missing.", 
            "Launch Failure", 
            win32con.MB_OK | win32con.MB_ICONERROR
        )
        os._exit(0)

    try:
        
        with open(LICENSE_FILENAME, "rb") as f:
            encrypted_content = f.read()
            
        fernet = Fernet(MASTER_KEY)
        decrypted_bytes = fernet.decrypt(encrypted_content)
        license_string = decrypted_bytes.decode('utf-8')
        if license_string != "Your-Key-value-PASSWORD":
            raise ValueError("Invalid internal passcode token.")
            
        return 
        
    except Exception:
        win32api.MessageBox(
            0, 
            "Critical Security Error.\n\nYour application license asset is corrupted, altered, or invalid.", 
            "Tamper Protection Activated", 
            win32con.MB_OK | win32con.MB_ICONERROR
        )
        os._exit(0)

def load_allowed_origin():
    if os.path.exists(CONFIG_FILENAME):
        try:
            with open(CONFIG_FILENAME, "r") as f:
                data = json.load(f)
                return data.get("ALLOWED_ORIGIN", "")
        except:
            pass
    return ""

def save_allowed_origin(domain_string):
    try:
        with open(CONFIG_FILENAME, "w") as f:
            json.dump({"ALLOWED_ORIGIN": domain_string.strip()}, f)
        return True
    except Exception as e:
        print(f"[QDoc Configuration Error] Failed to write preferences: {e}")
        return False

ALLOWED_ORIGIN = load_allowed_origin()

def load_application_logo(size=(64, 64)):
    if os.path.exists(LOGO_FILENAME):
        try:
            img = Image.open(LOGO_FILENAME)
            return img.resize(size, Image.Resampling.LANCZOS)
        except Exception as e:
            print(f"[QDoc Warning] Failed to load logo asset '{LOGO_FILENAME}': {e}")
            
    image = Image.new('RGB', size, color=(110, 68, 255))
    d = ImageDraw.Draw(image)
    text_y = int(size[1] / 2.5)
    text_x = int(size[0] / 4.5)
    d.text((text_x, text_y), "QDoc", fill=(255, 255, 255))
    return image

def apply_window_theme(root):
    root.configure(bg="#FBFBFC")
    root.eval('tk::PlaceWindow . center')

    if os.path.exists(WINDOW_ICON_FILENAME):
        try:
            root.iconphoto(True, ImageTk.PhotoImage(file=WINDOW_ICON_FILENAME))
        except:
            pass

    style = ttk.Style(root)
    style.theme_use("vista")
    style.configure("TLabel", background="#FBFBFC", foreground="#2D3142", font=("Segoe UI", 10))
    style.configure("Header.TLabel", background="#1A1C23", foreground="#FFFFFF", font=("Segoe UI", 12, "bold"))
    style.configure("Menu.TButton", font=("Segoe UI", 10), padding=8, width=18)
    return style

def print_pdf_with_options(pdf_bytes, printer_name, options):
    global USER_PREFERRED_PRINTER
    
    if not pdf_bytes.startswith(b"%PDF-"):
        print("[SECURITY ALERT] Rejected execution request: Data stream header does not match valid PDF magic bytes format!")
        return False

    secure_filename = f"qdoc_{secrets.token_hex(16)}.pdf"
    temp_path = os.path.join(os.environ.get("TEMP", "C:\\Windows\\Temp"), secure_filename)
    hPrinter = None
    
    try:
        with open(temp_path, "wb") as f:
            f.write(pdf_bytes)
            
        copies = int(options.get("copies", 1))
        duplex_setting = options.get("duplex", "single")
        
        PRINTER_DEFAULTS = {"DesiredAccess": win32print.PRINTER_ALL_ACCESS}
        
        try:
            hPrinter = win32print.OpenPrinter(printer_name, PRINTER_DEFAULTS)
        except Exception:
            if USER_PREFERRED_PRINTER:
                try:
                    printer_name = USER_PREFERRED_PRINTER
                    hPrinter = win32print.OpenPrinter(printer_name, PRINTER_DEFAULTS)
                except Exception:
                    printer_name = win32print.GetDefaultPrinter()
                    hPrinter = win32print.OpenPrinter(printer_name, PRINTER_DEFAULTS)
            else:
                printer_name = win32print.GetDefaultPrinter()
                hPrinter = win32print.OpenPrinter(printer_name, PRINTER_DEFAULTS)
        
        properties = win32print.GetPrinter(hPrinter, 2)
        devmode = properties['pDevMode']
        devmode.Copies = copies
        
        if duplex_setting == "duplex":
            devmode.Duplex = 2
        elif duplex_setting == "duplexshort":
            devmode.Duplex = 3
        else:
            devmode.Duplex = 1
            
        win32print.SetPrinter(hPrinter, 2, properties, 0)
        printer_arg = f'"{printer_name}"'
        win32api.ShellExecute(0, "printto", temp_path, printer_arg, ".", 0)
        return True
    except Exception as e:
        print(f"[QDoc Engine] System print pipeline execution failure: {e}")
        return False
    finally:
        if hPrinter:
            try: win32print.ClosePrinter(hPrinter)
            except: pass
            
        def delayed_cleanup(file_to_remove):
            import time
            try:
                time.sleep(4)  # Safe delay window for document reader release lock
                if os.path.exists(file_to_remove):
                    os.remove(file_to_remove)
            except:
                pass

        threading.Thread(target=delayed_cleanup, args=(temp_path,), daemon=True).start()

async def websocket_handler(websocket):
    global client_connected, ALLOWED_ORIGIN
    
    headers = websocket.request.headers
    request_origin = headers.get("Origin", "")
    
    if not ALLOWED_ORIGIN or request_origin.strip().lower() != ALLOWED_ORIGIN.strip().lower():
        print(f"[SECURITY REJECTION] Denied bridge access from unverified front-end destination window: {request_origin}")
        await websocket.close(1008, "Unauthorized Origin Request Blocked")
        return

    client_connected = True
    try:
        async for message in websocket:
            if len(message) > MAX_PAYLOAD_SIZE_BYTES:
                print("[SECURITY ALERT] Packet size error: Exceeds local processing limit thresholds.")
                await websocket.send(json.dumps({"status": "error", "message": "Payload limit violation"}))
                continue

            try:
                payload = json.loads(message)
                action = payload.get("action")
                
                if action == "get_printers":
                    raw_printers = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)
                    all_printer_names = [printer[2] for printer in raw_printers]
                    default_printer = USER_PREFERRED_PRINTER or win32print.GetDefaultPrinter()
                    
                    await websocket.send(json.dumps({
                        "status": "ready",
                        "printers": all_printer_names,
                        "default": default_printer
                    }))
                
                elif action == "print_file":
                    target_printer = payload.get("target_printer")
                    base64_string = payload.get("base64_data")
                    options = payload.get("options", {"copies": 1, "duplex": "single"})
                    
                    if not base64_string:
                        await websocket.send(json.dumps({"status": "error", "message": "Missing base64 data attributes"}))
                        continue
                    
                    file_bytes = base64.b64decode(base64_string)
                    success = print_pdf_with_options(file_bytes, target_printer, options)
                    
                    if success:
                        await websocket.send(json.dumps({"status": "success", "message": "Document submitted to printer stack"}))
                    else:
                        await websocket.send(json.dumps({"status": "error", "message": "Local validation check or print execution failed"}))
            except Exception as e:
                await websocket.send(json.dumps({"status": "error", "message": str(e)}))
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        client_connected = False

def start_websocket_server():
    async def main():
        async with websockets.serve(websocket_handler, "127.0.0.1", LOCAL_PORT):
            while running:
                await asyncio.sleep(1)
    try: asyncio.run(main())
    except: pass

class QDocDashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("QDoc Control Engine")
        self.root.geometry("760x480")
        self.root.resizable(False, False)
        
        apply_window_theme(self.root)
        
        self.root.protocol("WM_DELETE_WINDOW", self.minimize_to_tray)
        
        self.header_frame = tk.Frame(self.root, bg="#1A1C23", height=65)
        self.header_frame.pack(fill="x", side="top")
        self.header_frame.pack_propagate(False)

        logo_img = load_application_logo(size=(38, 38))
        self.tk_logo = ImageTk.PhotoImage(logo_img)
        logo_label = tk.Label(self.header_frame, image=self.tk_logo, bg="#1A1C23")
        logo_label.pack(side="left", padx=20, pady=12)

        title_label = tk.Label(self.header_frame, text="QDoc Local Service Manager", font=("Segoe UI", 14, "bold"), fg="#FFFFFF", bg="#1A1C23")
        title_label.pack(side="left", pady=12)
        
        self.top_status_badge = tk.Label(self.header_frame, text="INITIALIZING", font=("Segoe UI", 10, "bold"), padx=12, pady=4)
        self.top_status_badge.pack(side="right", padx=20, pady=16)
        
        self.main_body = tk.Frame(self.root, bg="#FBFBFC")
        self.main_body.pack(fill="both", expand=True)

        self.sidebar = tk.Frame(self.main_body, bg="#2D3142", width=200)
        self.sidebar.pack(fill="y", side="left")
        self.sidebar.pack_propagate(False)

        self.content_pane = tk.Frame(self.main_body, bg="#FBFBFC", padx=25, pady=20)
        self.content_pane.pack(fill="both", side="right", expand=True)

        self.setup_sidebar_buttons()
        self.show_overview_pane() 
        self.check_connection_loop()

    def setup_sidebar_buttons(self):
        btn_opts = {"font": ("Segoe UI", 10, "bold"), "fg": "#FFFFFF", "bg": "#3F445B", 
                    "activebackground": "#6E44FF", "activeforeground": "#FFFFFF", "relief": "flat", "pady": 8}
        
        tk.Label(self.sidebar, text="NAVIGATION", font=("Segoe UI", 8, "bold"), fg="#9CA3AF", bg="#2D3142", anchor="w").pack(fill="x", padx=15, pady=(20, 5))
        
        tk.Button(self.sidebar, text="Server Status", command=self.show_overview_pane, **btn_opts).pack(fill="x", padx=10, pady=3)
        tk.Button(self.sidebar, text="Link Account", command=self.show_domain_pane, **btn_opts).pack(fill="x", padx=10, pady=3)
        tk.Button(self.sidebar, text="Printer Profiles", command=self.show_printer_pane, **btn_opts).pack(fill="x", padx=10, pady=3)
        
        # Bottom exit rule
        tk.Button(self.sidebar, text="Hide Dashboard", command=self.minimize_to_tray, font=("Segoe UI", 9), fg="#9CA3AF", bg="#232733", activebackground="#D1D5DB", relief="flat").pack(fill="x", side="bottom", padx=10, pady=15)

    def clear_content_pane(self):
        for widget in self.content_pane.winfo_children():
            widget.destroy()

    def show_overview_pane(self):
        self.clear_content_pane()
        
        tk.Label(self.content_pane, text="System Service Status", font=("Segoe UI", 14, "bold"), fg="#1A1C23", bg="#FBFBFC").pack(anchor="w", pady=(0, 15))
        
        status_box = tk.LabelFrame(self.content_pane, text=" Connection Matrix ", font=("Segoe UI", 9, "bold"), bg="#FBFBFC", fg="#6E44FF", padx=15, pady=15)
        status_box.pack(fill="x", pady=5)

        tk.Label(status_box, text=f"Local Network Port: {LOCAL_PORT}", font=("Segoe UI", 10)).pack(anchor="w", pady=2)
        
        self.status_lbl = tk.Label(status_box, text="Syncing metrics...", font=("Segoe UI", 11, "bold"))
        self.status_lbl.pack(anchor="w", pady=6)
        
        self.desc_lbl = tk.Label(status_box, text="", wraplength=460, font=("Segoe UI", 10), fg="#4B5563", justify="left")
        self.desc_lbl.pack(anchor="w", pady=4)
        
        self.update_overview_ui_text()

    def update_overview_ui_text(self):
        """Helper to safely paint status changes inside the view canvas panel without breaking tabs"""
        if not hasattr(self, 'status_lbl') or not self.status_lbl.winfo_exists():
            return
            
        status_text = "Connected & Active" if client_connected else "Standby / Waiting"
        self.status_lbl.configure(text=f"Bridge Spooler Status: {status_text}")
        
        if client_connected:
            self.status_lbl.configure(fg="#2E7D32")
            desc_text = f"The QDoc platform is connected cleanly. Passing silent commands directly to your windows print architecture.\n\nAuthorized Origin: {ALLOWED_ORIGIN}"
        else:
            self.status_lbl.configure(fg="#C62828" if ALLOWED_ORIGIN else "#D97706")
            desc_text = f"Listening for handshakes exclusively from your assigned workspace.\n\nTarget Allowed Origin: {ALLOWED_ORIGIN if ALLOWED_ORIGIN else 'None Configured (Setup Required)'}"
        
        self.desc_lbl.configure(text=desc_text)

    def show_domain_pane(self):
        self.clear_content_pane()
        global ALLOWED_ORIGIN

        tk.Label(self.content_pane, text="Link Web Account Application", font=("Segoe UI", 14, "bold"), fg="#1A1C23", bg="#FBFBFC").pack(anchor="w", pady=(0, 15))
        
        tk.Label(self.content_pane, text="Provide your unique application domain path string below. This acts as an ironclad security lock ensuring arbitrary scripts on foreign locations cannot hijack your machine's hardware spools.", wraplength=480, justify="left", fg="#4B5563").pack(anchor="w", pady=(0, 15))

        entry_frame = tk.LabelFrame(self.content_pane, text=" Security Identity Mapping ", font=("Segoe UI", 9, "bold"), bg="#FBFBFC", fg="#6E44FF", padx=15, pady=15)
        entry_frame.pack(fill="x")

        tk.Label(entry_frame, text="Target Connection Web URL String:", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=2)
        
        domain_var = tk.StringVar(value=ALLOWED_ORIGIN)
        entry = ttk.Entry(entry_frame, textvariable=domain_var, font=("Segoe UI", 11))
        entry.pack(fill="x", pady=6)
        entry.focus()

        tk.Label(entry_frame, text="Examples: https://app.qdoc.io  or  http://localhost:3000", font=("Segoe UI", 9, "italic"), fg="#9CA3AF").pack(anchor="w")

        def save_domain():
            global ALLOWED_ORIGIN
            chosen_domain = domain_var.get().strip()
            if chosen_domain.endswith("/"):
                chosen_domain = chosen_domain[:-1]

            if not chosen_domain.startswith("http://") and not chosen_domain.startswith("https://"):
                win32api.MessageBox(0, "Invalid Format! Domain entries must explicitly begin with http:// or https://", "Configuration Failure", win32con.MB_OK | win32con.MB_ICONWARNING)
                return

            if save_allowed_origin(chosen_domain):
                ALLOWED_ORIGIN = chosen_domain
                win32api.MessageBox(0, f"Domain Rules Set Cleanly!\nAuthorized App: {ALLOWED_ORIGIN}", "Settings Updated", win32con.MB_OK | win32con.MB_ICONINFORMATION)
                self.show_overview_pane()
            else:
                win32api.MessageBox(0, "Failed to write workspace configuration updates to file assets.", "Error", win32con.MB_OK | win32con.MB_ICONERROR)

        tk.Button(self.content_pane, text="Establish Secure Connection Rules", command=save_domain, font=("Segoe UI", 10, "bold"), bg="#6E44FF", fg="#FFFFFF", activebackground="#5E31D6", relief="flat", padx=15, pady=6).pack(anchor="e", pady=15)

    def show_printer_pane(self):
        self.clear_content_pane()
        global USER_PREFERRED_PRINTER

        try:
            raw_printers = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)
            installed_printers = [printer[2] for printer in raw_printers]
            system_default = win32print.GetDefaultPrinter()
        except Exception as e:
            tk.Label(self.content_pane, text=f"Could not load local print architectures: {e}", fg="#C62828").pack(anchor="w")
            return

        tk.Label(self.content_pane, text="Printer Profile Configuration", font=("Segoe UI", 14, "bold"), fg="#1A1C23", bg="#FBFBFC").pack(anchor="w", pady=(0, 15))
        pref_frame = tk.LabelFrame(self.content_pane, text=" Primary Device Spool Target ", font=("Segoe UI", 9, "bold"), bg="#FBFBFC", fg="#6E44FF", padx=15, pady=10)
        pref_frame.pack(fill="x", pady=(0, 10))

        combo = ttk.Combobox(pref_frame, values=installed_printers, state="readonly", font=("Segoe UI", 10))
        combo.pack(fill="x", pady=5)

        if USER_PREFERRED_PRINTER in installed_printers:
            combo.set(USER_PREFERRED_PRINTER)
        elif system_default in installed_printers:
            combo.set(system_default)
        else:
            combo.set(installed_printers[0] if installed_printers else "")

        def save_printer_pref():
            global USER_PREFERRED_PRINTER
            USER_PREFERRED_PRINTER = combo.get()
            win32api.MessageBox(0, f"Preference locked to:\n{USER_PREFERRED_PRINTER}", "Settings Saved", win32con.MB_OK | win32con.MB_ICONINFORMATION)
            self.show_printer_pane() # Redraw view to update tags

        tk.Button(pref_frame, text="Save As Preferred Printer", command=save_printer_pref, font=("Segoe UI", 9, "bold"), bg="#2D3142", fg="#FFFFFF", relief="flat", padx=10, pady=3).pack(anchor="e", pady=3)
        driver_frame = tk.LabelFrame(self.content_pane, text=" Detected Available Driver Mapping ", font=("Segoe UI", 9, "bold"), bg="#FBFBFC", fg="#6E44FF", padx=10, pady=10)
        driver_frame.pack(fill="both", expand=True)

        list_container = tk.Frame(driver_frame, bg="#FFFFFF", bd=1, relief="solid")
        list_container.pack(fill="both", expand=True, pady=2)

        scrollbar = tk.Scrollbar(list_container, orient="vertical")
        listbox = tk.Listbox(list_container, yscrollcommand=scrollbar.set, font=("Segoe UI", 9), bd=0, highlightthickness=0, selectbackground="#6E44FF", selectforeground="#FFFFFF")
        scrollbar.config(command=listbox.yview)
        scrollbar.pack(side="right", fill="y")
        listbox.pack(side="left", fill="both", expand=True, padx=5, pady=2)

        for name in installed_printers:
            tags = []
            if name == system_default: tags.append("System Default")
            if name == USER_PREFERRED_PRINTER: tags.append("User Preferred")
            display_text = f"  {name}   [{' | '.join(tags)}]" if tags else f"  {name}"
            listbox.insert(tk.END, display_text)

    def check_connection_loop(self):
        global client_connected
        try:
            if client_connected:
                self.top_status_badge.config(text="ONLINE", fg="#FFFFFF", bg="#16A34A")
            else:
                self.top_status_badge.config(text="STANDBY", fg="#FFFFFF", bg="#D97706")
            self.update_overview_ui_text()
        except: 
            pass
        self.root.after(1000, self.check_connection_loop)

    def minimize_to_tray(self):
        self.root.withdraw()


def show_dashboard_safely():
    if root_window:
        root_window.after(0, root_window.deiconify)
        root_window.after(0, root_window.lift)

def shutdown_application_completely():
    global running, root_window, tray_icon
    running = False
    if tray_icon:
        tray_icon.stop()
    if root_window:
        root_window.after(0, root_window.destroy)

def start_tray_loop():
    global tray_icon
    image = load_application_logo(size=(64, 64))
    tray_icon = pystray.Icon("QDoc", image, title="QDoc Local Printer Engine", menu=pystray.Menu(
        pystray.MenuItem("Open Control Dashboard", lambda icon, item: show_dashboard_safely()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Exit Application", lambda icon, item: shutdown_application_completely())
    ))
    tray_icon.run()

if __name__ == "__main__":
    # Absolute peak gatekeeper validation execution
    check_license_or_die()
    
    print("[QDoc Client] License verified. Booting system engine background services...")
    server_thread = threading.Thread(target=start_websocket_server, daemon=True)
    server_thread.start()
    
    tray_thread = threading.Thread(target=start_tray_loop, daemon=True)
    tray_thread.start()
    
    root_window = tk.Tk()
    dashboard_app = QDocDashboard(root_window)
    if ALLOWED_ORIGIN:
        root_window.withdraw()
        
    root_window.mainloop()