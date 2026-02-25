import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import requests
import json
import os
import time
import threading
import webbrowser
from urllib.parse import urljoin
from datetime import datetime

# ==========================================
# PART 1: Dasht API Client
# ==========================================

class DashtClient:
    def __init__(self, base_url, generation_version):
        self.base_url = base_url.rstrip('/')
        self.generation_version = generation_version
        
        # Storage Path for Tokens
        self.storage_path = os.path.join(os.getcwd(), 'dasht_cache')
        if not os.path.exists(self.storage_path):
            os.makedirs(self.storage_path)

        # State Variables
        self.access_token = None
        self.refresh_token = None
        self.load_auth_state()

    def _get_state_file_path(self):
        return os.path.join(self.storage_path, "dasht_auth.json")

    def load_auth_state(self):
        path = self._get_state_file_path()
        if os.path.exists(path):
            try:
                with open(path, 'r') as f:
                    state = json.load(f)
                
                self.access_token = state.get('access_token')
                self.refresh_token = state.get('refresh_token')
            except Exception:
                self.access_token = None
                self.refresh_token = None

    def save_auth_state(self):
        state = {
            'access_token': self.access_token,
            'refresh_token': self.refresh_token,
            'base_url': self.base_url,
            'saved_at': datetime.now().isoformat()
        }
        with open(self._get_state_file_path(), 'w') as f:
            json.dump(state, f, indent=4)

    def clear_auth_state(self):
        path = self._get_state_file_path()
        if os.path.exists(path):
            os.remove(path)
        self.access_token = None
        self.refresh_token = None

    def get_headers(self, include_auth=True):
        headers = {
            'GenerationVersion': str(self.generation_version),
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        if include_auth and self.access_token:
            headers['Authorization'] = f"Bearer {self.access_token}"
        return headers

    def refresh_access_token(self):
        """Automatically called when an Access Token expires (401 response)."""
        if not self.refresh_token:
            return False

        url = urljoin(self.base_url + '/', 'Users/Refresh')
        headers = self.get_headers(include_auth=False)
        payload = {"RefreshToken": self.refresh_token}

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=15)
            if 200 <= resp.status_code < 300:
                try:
                    json_resp = resp.json()
                    self.access_token = json_resp.get('AccessToken')
                    # Keep the new refresh token if the API rotates it
                    if 'RefreshToken' in json_resp and json_resp['RefreshToken']:
                        self.refresh_token = json_resp.get('RefreshToken')
                    self.save_auth_state()
                    return True
                except Exception:
                    pass
            return False
        except Exception:
            return False

    def login(self, guid):
        url = urljoin(self.base_url + '/', 'Users/Login')
        headers = self.get_headers(include_auth=False)
        payload = {"Guid": guid}

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=15)
            try:
                json_resp = resp.json()
            except:
                json_resp = {'raw': resp.text}

            if 200 <= resp.status_code < 300:
                self.access_token = json_resp.get('AccessToken')
                self.refresh_token = json_resp.get('RefreshToken')
                self.save_auth_state()
                return {'success': True, 'status': resp.status_code, 'data': json_resp, 'message': 'Login Successful'}
            else:
                return {'success': False, 'status': resp.status_code, 'message': json_resp.get('Message', 'Authentication Failed'), 'data': json_resp}
        except Exception as e:
            return {'success': False, 'status': 0, 'message': str(e)}

    def request(self, method, endpoint, params=None, data=None, is_retry=False):
        url = urljoin(self.base_url + '/', endpoint.lstrip('/'))
        headers = self.get_headers(include_auth=True)

        try:
            if method == 'GET':
                resp = requests.get(url, headers=headers, params=params, timeout=30)
            elif method == 'DELETE':
                resp = requests.delete(url, headers=headers, params=params, timeout=30)
            elif method == 'PUT':
                resp = requests.put(url, headers=headers, params=params, json=data, timeout=30)
            elif method == 'PATCH':
                resp = requests.patch(url, headers=headers, params=params, json=data, timeout=30)
            else: # POST
                resp = requests.post(url, headers=headers, params=params, json=data, timeout=30)
            
            # --- AUTO REFRESH LOGIC ---
            if resp.status_code == 401 and not is_retry and self.refresh_token:
                if self.refresh_access_token():
                    # If refresh successful, retry the exact same request once with the new token
                    return self.request(method, endpoint, params, data, is_retry=True)

            try:
                json_resp = resp.json()
            except:
                json_resp = {'raw': resp.text}

            return {'success': 200 <= resp.status_code < 300, 'status': resp.status_code, 'data': json_resp, 'headers_sent': headers}
        
        except Exception as e:
            return {'success': False, 'status': 0, 'message': str(e), 'headers_sent': headers}


# ==========================================
# PART 2: GUI Application
# ==========================================

class DashtTesterApp:
    # Extracted from docs.json
    COMMON_ENDPOINTS = [
        "BankAccounts", "Banks", "Customers", "ItemProperties", 
        "Items#102", "Items#103", "Items/Inventories", "ItemSalePrices", 
        "Locations", "PartyGroups", "Quotations", "Receipts", 
        "ReturnedSaleInvoices", "SaleInvoices", "SaleTypes", "Seller", 
        "Stocks", "Units", "Users/Refresh"
    ]

    def __init__(self, root):
        self.root = root
        self.root.title("Dasht API Tester")
        self.root.geometry("1050x850")
        
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TButton', font=('Segoe UI', 10), padding=5)
        style.configure('TLabel', font=('Segoe UI', 10))
        style.configure('Header.TLabel', font=('Segoe UI', 12, 'bold'), foreground='#2c3e50')

        self.client = None
        self._build_ui()

    def _build_ui(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        header_frame = ttk.Frame(main_frame)
        header_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(header_frame, text="Dasht API Workspace", style='Header.TLabel').pack(side=tk.LEFT)
        
        self.auth_status_var = tk.StringVar(value="Status: 🔴 Not Authenticated")
        ttk.Label(header_frame, textvariable=self.auth_status_var, font=('Segoe UI', 10, 'bold')).pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(main_frame)
        self.notebook.pack(fill=tk.X, expand=False, pady=5)

        # Tab 1: Configuration & Login
        self.tab_login = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(self.tab_login, text=" ⚙️ Settings & Auth ")
        self._build_login_tab()

        # Tab 2: API Request Builder
        self.tab_api = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(self.tab_api, text=" 🚀 Request Builder ")
        self._build_api_test_tab()

        action_frame = ttk.LabelFrame(main_frame, text="Quick Actions", padding=10)
        action_frame.pack(fill=tk.X, pady=10)
        
        ttk.Button(action_frame, text="🔑 Login / Init Client", command=self.run_login_thread).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="🔌 Test Connection", command=self.test_connection_thread).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="🌐 Open API Docs", command=self.open_docs).pack(side=tk.LEFT, padx=5)
        
        # Right aligned buttons
        right_frame = ttk.Frame(action_frame)
        right_frame.pack(side=tk.RIGHT)
        ttk.Button(right_frame, text="🗑 Clear Cache & Logout", command=self.clear_cache).pack(side=tk.LEFT, padx=5)

        log_frame = ttk.LabelFrame(main_frame, text="Console & Logs", padding=5)
        log_frame.pack(fill=tk.BOTH, expand=True)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, state='disabled', font=('Consolas', 9), height=12)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        self.log_text.tag_config('INFO', foreground='black')
        self.log_text.tag_config('SUCCESS', foreground='#27ae60')
        self.log_text.tag_config('ERROR', foreground='#c0392b')
        self.log_text.tag_config('DEBUG', foreground='#2980b9')
        self.log_text.tag_config('HEADER', background='#ecf0f1', foreground='#2c3e50', font=('Consolas', 10, 'bold'))

    def _build_login_tab(self):
        f = self.tab_login
        self.entry_url = self._add_field(f, "Dasht API Base URL:", "http://localhost:8080/api", 0)
        self.entry_ver = self._add_field(f, "Generation Version (Header):", "103", 1)
        self.entry_guid = self._add_field(f, "User Guid (Login):", "YOUR-GUID-HERE", 2)
        
        help_text = "Note: Dasht API requires a 'GenerationVersion' header (usually 102 or 103) and uses Guid-based login to issue Bearer tokens."
        ttk.Label(f, text=help_text, foreground="gray").grid(row=3, column=1, sticky='w', pady=10)

    def _build_api_test_tab(self):
        f = self.tab_api
        
        # Top Row: Endpoint, Method, Send
        top_frame = ttk.Frame(f)
        top_frame.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(top_frame, text="Method:").pack(side=tk.LEFT, padx=(0, 5))
        self.api_method_var = tk.StringVar(value="GET")
        methods = ttk.Combobox(top_frame, textvariable=self.api_method_var, values=["GET", "POST", "PUT", "PATCH", "DELETE"], state="readonly", width=8)
        methods.pack(side=tk.LEFT, padx=5)
        
        ttk.Label(top_frame, text="Endpoint:").pack(side=tk.LEFT, padx=5)
        self.api_endpoint_var = tk.StringVar(value="Customers")
        endpoints = ttk.Combobox(top_frame, textvariable=self.api_endpoint_var, values=self.COMMON_ENDPOINTS, width=40)
        endpoints.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        send_btn = ttk.Button(top_frame, text="▶ Send Request", command=self.send_api_request_thread)
        send_btn.pack(side=tk.LEFT, padx=10)

        # Response Code Label
        self.api_status_var = tk.StringVar(value="Waiting for request...")
        ttk.Label(f, textvariable=self.api_status_var, font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(0, 5))

        # PanedWindow for Request Body / Response side-by-side or tabs
        self.api_notebook = ttk.Notebook(f)
        self.api_notebook.pack(fill=tk.BOTH, expand=True)
        
        # Request Body Tab
        body_frame = ttk.Frame(self.api_notebook)
        self.api_notebook.add(body_frame, text=" { } Request Body (JSON) ")
        self.api_body_text = scrolledtext.ScrolledText(body_frame, font=('Consolas', 10))
        self.api_body_text.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        self.api_body_text.insert(tk.END, "{\n\n}")
        
        # Response Tab
        response_frame = ttk.Frame(self.api_notebook)
        self.api_notebook.add(response_frame, text=" ↳ Response Data ")
        self.api_response_text = scrolledtext.ScrolledText(response_frame, font=('Consolas', 10), state='disabled')
        self.api_response_text.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

    def _add_field(self, parent, label, default, row):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='e', padx=5, pady=5)
        entry = ttk.Entry(parent, width=50)
        entry.insert(0, default)
        entry.grid(row=row, column=1, sticky='w', padx=5, pady=5)
        return entry

    def log(self, message, level='INFO'):
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] ", 'INFO')
        self.log_text.insert(tk.END, f"{message}\n", level)
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')

    def log_header(self, title):
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, f"\n=== {title} ===\n", 'HEADER')
        self.log_text.config(state='disabled')

    def log_json(self, data, label="Data"):
        pretty = json.dumps(data, indent=2, ensure_ascii=False)
        self.log(f"{label}:\n{pretty}", 'DEBUG')

    def clear_cache(self):
        try:
            if self.client:
                self.client.clear_auth_state()
            cache_dir = os.path.join(os.getcwd(), 'dasht_cache')
            if os.path.exists(cache_dir):
                for f in os.listdir(cache_dir):
                    os.remove(os.path.join(cache_dir, f))
            self.auth_status_var.set("Status: 🔴 Logged Out")
            self.client = None
            self.log("Cache cleared and user logged out.", "SUCCESS")
        except Exception as e:
            self.log(f"Error clearing cache: {e}", "ERROR")

    def run_login_thread(self):
        t = threading.Thread(target=self.run_login)
        t.start()
        
    def test_connection_thread(self):
        t = threading.Thread(target=self.test_connection)
        t.start()
        
    def send_api_request_thread(self):
        t = threading.Thread(target=self.send_api_request)
        t.start()

    def open_docs(self):
        base_url = self.entry_url.get().rstrip('/')
        if base_url:
            docs_url = f"{base_url}/docs" 
            webbrowser.open(docs_url)
            self.log(f"Opening browser: {docs_url}", "INFO")
        else:
            messagebox.showerror("Error", "URL field is empty.")

    def test_connection(self):
        base_url = self.entry_url.get().rstrip('/')
        if not base_url:
            self.log("Cannot test connection: URL field is empty.", "ERROR")
            messagebox.showwarning("Warning", "Please enter a Base URL to test.")
            return
            
        self.log(f"Testing connection to {base_url} ...", "INFO")
        try:
            # Send a quick GET request to check if the server responds
            test_url = f"{base_url}/docs"
            self.api_status_var.set("Status: ⏳ Pinging Server...")
            self.root.update()
            
            response = requests.get(test_url, timeout=5)
            self.log(f"Connection Successful! Server responded with Status {response.status_code}.", "SUCCESS")
            self.api_status_var.set("Status: 🟢 Server Reachable")
            messagebox.showinfo("Success", f"Web service is running and reachable!\nTarget: {test_url}\nStatus: {response.status_code}")
            
        except requests.exceptions.ConnectionError:
            self.log("Connection Failed: Target machine actively refused it or is offline.", "ERROR")
            self.api_status_var.set("Status: 🔴 Server Offline")
            messagebox.showerror("Connection Error", f"Could not connect to:\n{base_url}\n\nIs the Dasht web service running?")
        except requests.exceptions.Timeout:
            self.log("Connection Failed: Request timed out.", "ERROR")
            self.api_status_var.set("Status: 🔴 Timeout")
            messagebox.showerror("Timeout Error", "Connection timed out. Server might be overloaded or unreachable.")
        except Exception as e:
            self.log(f"Connection Test Error: {str(e)}", "ERROR")
            self.api_status_var.set("Status: ❌ Error")
            messagebox.showerror("Error", f"Failed to test connection:\n{str(e)}")

    def send_api_request(self):
        if not self.client:
            messagebox.showwarning("Not Initialized", "Please click 'Login / Init Client' first.")
            self.notebook.select(0)
            return

        method = self.api_method_var.get()
        endpoint = self.api_endpoint_var.get()
        body_content = self.api_body_text.get("1.0", tk.END).strip()
        
        request_data = None
        if method in ['POST', 'PUT', 'PATCH'] and body_content and body_content != "{}":
            try:
                request_data = json.loads(body_content)
            except json.JSONDecodeError:
                messagebox.showerror("JSON Error", "Invalid JSON format in Request Body")
                return

        try:
            self.api_status_var.set("Status: ⏳ Sending...")
            self.root.update()

            # Execute Request
            response = self.client.request(method, endpoint, data=request_data)
            
            # Update UI
            if response['success']:
                self.api_status_var.set(f"HTTP {response['status']} | ✅ Success")
                pretty_resp = json.dumps(response['data'], indent=4, ensure_ascii=False)
                self._update_response_text(pretty_resp)
                self.log(f"{method} /{endpoint} -> {response['status']}", "SUCCESS")
            else:
                self.api_status_var.set(f"HTTP {response['status']} | ❌ Error")
                err_data = response.get('data', response.get('message', 'Unknown Error'))
                if isinstance(err_data, dict):
                    pretty_err = json.dumps(err_data, indent=4, ensure_ascii=False)
                else:
                    pretty_err = str(err_data)
                self._update_response_text(pretty_err)
                self.log(f"{method} /{endpoint} -> Failed ({response['status']})", "ERROR")
            
            # Switch to response tab
            self.api_notebook.select(1)
            
            # Log headers for debugging
            self.log_json(response['headers_sent'], f"Headers Sent to /{endpoint}")

        except Exception as e:
            self.api_status_var.set("Status: ❌ Exception")
            self._update_response_text(f"Exception Occurred:\n{str(e)}")
            self.log(f"Exception: {str(e)}", "ERROR")

    def _update_response_text(self, text):
        self.api_response_text.config(state='normal')
        self.api_response_text.delete("1.0", tk.END)
        self.api_response_text.insert(tk.END, text)
        self.api_response_text.config(state='disabled')

    def run_login(self):
        try:
            self.log_header("Initializing Dasht Client")
            
            url = self.entry_url.get()
            gen_ver = self.entry_ver.get()
            guid = self.entry_guid.get()

            if not all([url, gen_ver, guid]):
                self.log("Please fill all required Configuration fields.", "ERROR")
                return

            # Initialize Client
            self.client = DashtClient(url, gen_ver)

            # Check if token exists in cache
            if self.client.access_token:
                self.log("Found cached Access Token. Testing connection (auto-refresh if expired)...", "INFO")
                # Test validity with a simple GET
                test_res = self.client.request('GET', 'Units', params={'limit': 1})
                if test_res['success']:
                    self.auth_status_var.set("Status: 🟢 Authenticated")
                    self.log("Access is valid (Cached/Refreshed).", "SUCCESS")
                    self.notebook.select(1)
                    return
                else:
                    self.log("Cached token invalid/expired and refresh failed. Attempting fresh login.", "INFO")

            # Perform Login
            self.log(f"Sending Login request with Guid: {guid}", "INFO")
            status = self.client.login(guid)
            
            if status['success']:
                self.auth_status_var.set("Status: 🟢 Authenticated")
                self.log("Login Successful! Access Token saved.", "SUCCESS")
                self.notebook.select(1) # Switch to Request Builder
            else:
                self.auth_status_var.set("Status: 🔴 Login Failed")
                self.log(f"Login Failed: {status.get('message')}", "ERROR")
                self.log_json(status.get('data', {}), "Error Details")

        except Exception as e:
            self.log(f"Critical Exception: {str(e)}", "ERROR")


if __name__ == "__main__":
    root = tk.Tk()
    app = DashtTesterApp(root)
    root.mainloop()