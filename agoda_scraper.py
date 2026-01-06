import tkinter as tk
from tkinter import ttk, messagebox
from tkcalendar import DateEntry
from datetime import datetime, timedelta
import threading
import sys
import pandas as pd
import time
import winsound  # For sound alert
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from webdriver_manager.chrome import ChromeDriverManager

# --- Scraper Logic ---

def setup_driver():
    """Setup Chrome Driver"""
    options = webdriver.ChromeOptions()
    # options.add_argument('--headless') 
    options.add_argument('--start-maximized')
    options.add_argument('--disable-gpu')
    options.add_argument('--no-sandbox')
    options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36')
    
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    return driver

def scroll_to_bottom(driver):
    """Scroll to load more results with optimized incremental scrolling"""
    print("กำลังเลื่อนหน้าจอเพื่อโหลดข้อมูลเพิ่มเติม... (Script is scrolling...)")
    
    last_height = driver.execute_script("return document.body.scrollHeight")
    no_change_count = 0
    max_scroll_attempts = 60
    
    for i in range(max_scroll_attempts): 
        # Scroll down
        driver.execute_script("window.scrollBy(0, 800);")
        time.sleep(1) # Reduced sleep
        
        # Check height every 5 scrolls
        if i % 5 == 0:
            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                no_change_count += 1
                
                # Try clicking "Show more" button if we are stuck
                if no_change_count >= 2:
                    try:
                        show_more = driver.find_element(By.XPATH, "//button[contains(text(), 'Show more') or contains(text(), 'แสดงเพิ่มเติม') or contains(@aria-label, 'Load more')]")
                        driver.execute_script("arguments[0].click();", show_more)
                        time.sleep(2)
                        no_change_count = 0
                    except:
                        pass
                
                if no_change_count >= 5: # Stop early if truly stuck
                    break
            else:
                no_change_count = 0
                last_height = new_height

def scrape_agoda(city_id, checkin, checkout, adults, rooms, log_callback=print, pause_callback=None, pause_enabled=False):
    """Main scraping function with logging callback and pause support"""
    base_url = "https://www.agoda.com/th-th/search"
    url = f"{base_url}?city={city_id}&checkIn={checkin}&checkOut={checkout}&rooms={rooms}&adults={adults}&locale=th-th"
    
    log_callback(f"Opening URL: {url}")
    driver = setup_driver()
    all_hotels_data = [] # Keep all data
    current_page = 1
    
    try:
        driver.get(url)
        time.sleep(5) # Wait for initial load
        
        try:
            webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except:
            pass

        while True:
            log_callback(f"--- Processing Page {current_page} ---")
            # Retry mechanism for data integrity
            max_retries = 3
            page_hotels_data = []
            
            for attempt in range(max_retries):
                if attempt > 0:
                    log_callback(f"⚠️ ข้อมูลไม่ครบ ({len(page_hotels_data)}/{len(hotel_cards)}) เริ่มต้นเลื่อนหน้าจอใหม่ รอบที่ {attempt+1}... (Retrying with full re-scroll...)")
                    # Scroll to top to reset lazy loading
                    driver.execute_script("window.scrollTo(0, 0);")
                    time.sleep(2)
                    # Re-run scroll logic to ensure everything loads
                    scroll_to_bottom(driver)
                else:
                    scroll_to_bottom(driver)

                log_callback(f"Extracting data from Page {current_page} (Attempt {attempt+1})...")
                
                # Find elements again to avoid StaleElementReferenceException
                hotel_cards = driver.find_elements(By.CSS_SELECTOR, "li[data-selenium='hotel-item']")
                if not hotel_cards:
                     hotel_cards = driver.find_elements(By.CSS_SELECTOR, "li[data-hotelid]")

                current_attempt_data = []
                invalid_count = 0
                duplicate_count = 0
                
                log_callback(f"Found {len(hotel_cards)} hotels on this page.")

                for i, card in enumerate(hotel_cards):
                    try:
                        name_el = card.find_element(By.TAG_NAME, 'h3')
                        name = name_el.text.strip()
                    except:
                        name = "N/A"
                    
                    if name == "N/A":
                        # Try to wait/scroll to element?
                        try:
                             driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", card)
                             name_el = card.find_element(By.TAG_NAME, 'h3')
                             name = name_el.text.strip()
                        except:
                             pass
                    
                    if name == "N/A":
                        invalid_count += 1
                        # Log snippet for debugging
                        try:
                            snippet = card.text[:50].replace('\n', ' ')
                            log_callback(f"   -> Item {i+1} invalid. Text: {snippet}...")
                            
                            # PAUSE ON INVALID LOGIC
                            if pause_enabled and pause_callback:
                                log_callback(f"🛑 PAUSED at Item {i+1} due to Invalid Data. Please check browser.")
                                
                                # Play sound
                                try:
                                    winsound.Beep(1000, 500) # Frequency 1000Hz, Duration 500ms
                                    winsound.Beep(1000, 500)
                                except:
                                    pass
                                    
                                pause_callback() # WAIT HERE until user resumes
                                log_callback(f"▶️ Resuming...")
                                
                        except:
                            pass
                        continue

                    # Star Rating - Improved Selector (Screen Reader Text)
                    try:
                        # Look for the container first
                        star_container = card.find_element(By.CSS_SELECTOR, 'div[data-testid="rating-container"]')
                        # Get the hidden text for screen readers (e.g., "4 ดาวจาก 5 ดาว")
                        star_text = star_container.get_attribute("textContent").strip()
                        
                        if not star_text:
                             # Fallback: try to find the specific span if textContent is empty (unlikely)
                             star_text = star_container.find_element(By.CSS_SELECTOR, "span[class*='ScreenReaderOnly']").text.strip()

                        import re
                        # Look for single digit or decimal at start of string
                        match = re.search(r'^(\d+(\.\d+)?)', star_text)
                        if match:
                            stars = match.group(1)
                        else:
                            stars = star_text # Keep original text if regex fails
                    except:
                        stars = "N/A"
                    
                    # Review Score
                    try:
                        score_el = card.find_element(By.CSS_SELECTOR, ".ReviewWithDemographic span, [data-selenium='review-score']")
                        score = score_el.text.strip()
                    except:
                        score = "N/A"

                    item = {
                        "ชื่อโรงแรม (Name)": name,
                        "ระดับดาว (Stars)": stars,
                        "คะแนนรีวิว (Score)": score
                    }
                    
                
                # Check local duplicates for this page attempt
                    if item not in current_attempt_data:
                        current_attempt_data.append(item)
                    else:
                        duplicate_count += 1
                        log_callback(f"   ->(Local Duplicate Skip): {name} (Item No.{i+1})")
                
                # Check quality - Retry if ANY invalid names found (Strict Mode)
                page_hotels_data = current_attempt_data
                
                if len(hotel_cards) == 0:
                     if attempt < max_retries - 1:
                         log_callback(f"⚠️ ไม่พบข้อมูลโรงแรม (0 found) ลองใหม่... (Retrying...)")
                         time.sleep(2)
                         continue
                     else:
                         log_callback("⚠️ ไม่พบข้อมูลในหน้านี้ (End of results or error)")
                         break

                # Strict threshold: If even 1 item is invalid, we retry (unless it's the last attempt)
                if invalid_count == 0: 
                    log_callback(f"✅ ข้อมูลครบถ้วน (Found: {len(hotel_cards)}, Valid: {len(page_hotels_data)}, Local Dupes: {duplicate_count})")
                    break 
                
                if attempt == max_retries - 1:
                     log_callback(f"⚠️ ครบกำหนดลองใหม่ (Saved {len(page_hotels_data)} / Found {len(hotel_cards)} | Invalid {invalid_count})")

            # Add to main list avoiding global duplicates
            new_added = 0
            global_dupes = []
            for item in page_hotels_data:
                if item not in all_hotels_data:
                    all_hotels_data.append(item)
                    new_added += 1
                else:
                    global_dupes.append(item["ชื่อโรงแรม (Name)"])
            
            # Save incrementally
            if page_hotels_data:
                df = pd.DataFrame(all_hotels_data)
                filename = f"agoda_hotels_{checkin}.csv"
                df.to_csv(filename, index=False, encoding='utf-8-sig')
                
                # Enhanced Logging
                if global_dupes:
                    log_callback(f"   -> (Global Duplicate Skip {len(global_dupes)} item(s)): {', '.join(global_dupes)}")
                
                log_callback(f"Saved +{new_added} new hotels (Total: {len(all_hotels_data)}) to {filename}")

            # Try to find Next button
            try:
                next_btn = driver.find_element(By.ID, "paginationNext")
                if next_btn.is_enabled():
                    log_callback("Going to next page...")
                    driver.execute_script("arguments[0].scrollIntoView();", next_btn)
                    time.sleep(1)
                    driver.execute_script("arguments[0].click();", next_btn)
                    time.sleep(5) # Wait for next page load
                    current_page += 1
                else:
                    log_callback("Last page reached (Next button disabled).")
                    break
            except:
                log_callback("Next button not found (End of results).")
                break
            
        return all_hotels_data

    except Exception as e:
        log_callback(f"Error: {e}")
        return all_hotels_data
    # FINALLY BLOCK REMOVED: Browser stays open
    # finally:
    #     driver.quit()

# --- GUI Application ---

class TextRedirector(object):
    def __init__(self, widget):
        self.widget = widget

    def write(self, str):
        self.widget.after(0, self.append_text, str)
    
    def flush(self):
        pass

    def append_text(self, str):
        self.widget.insert(tk.END, str)
        self.widget.see(tk.END)

class AgodaApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Agoda Hotel Scraper 🏨")
        self.root.geometry("520x750") # Create more space for new controls
        
        # Popular cities map
        self.cities = {
            "Bangkok (กรุงเทพฯ)": 9395,
            "Chiang Rai (เชียงราย)": 4234,
            "Songkhla (สงขลา)": 17392,
            "Phuket (ภูเก็ต)": 16056,
            "Nakhon Ratchasima (นครราชสีมา)": 702243,
            "Surat Thani (สุราษฎร์ธานี)": 2570,
            "Krabi (กระบี่)": 14865,
            "Prachuap Khiri Khan (ประจวบคีรีขันธ์)": 18732,
            "Hua Hin / Cha-am (หัวหิน/ชะอำ)": 17019,
            "Rayong (ระยอง)": 217
        }
        
        self.resume_event = threading.Event()
        self.create_widgets()
        
    def create_widgets(self):
        style = ttk.Style()
        style.configure('TLabel', font=('Segoe UI', 10))
        style.configure('TButton', font=('Segoe UI', 11, 'bold'))
        
        # Header
        header = ttk.Label(self.root, text="Agoda Data Scraper", font=('Segoe UI', 16, 'bold'))
        header.pack(pady=10)

        # --- Input Frame ---
        input_frame = ttk.LabelFrame(self.root, text="Search Settings (ตั้งค่าการค้นหา)", padding=15)
        input_frame.pack(fill="x", padx=15, pady=5)
        
        # City
        ttk.Label(input_frame, text="City (จังหวัด):").grid(row=0, column=0, sticky="w", pady=5)
        self.city_var = tk.StringVar(value="Phuket (ภูเก็ต)")
        self.city_combo = ttk.Combobox(input_frame, textvariable=self.city_var, values=list(self.cities.keys()))
        self.city_combo.grid(row=0, column=1, sticky="ew", pady=5)
        
        # Dates
        today = datetime.now()
        tomorrow = today + timedelta(days=1)
        day_after = today + timedelta(days=2)
        
        ttk.Label(input_frame, text="Check-in:").grid(row=1, column=0, sticky="w", pady=5)
        self.checkin_entry = DateEntry(input_frame, width=12, background='darkblue',
                                       foreground='white', borderwidth=2, date_pattern='yyyy-mm-dd')
        self.checkin_entry.set_date(tomorrow)
        self.checkin_entry.grid(row=1, column=1, sticky="w", pady=5)
        
        ttk.Label(input_frame, text="Check-out:").grid(row=2, column=0, sticky="w", pady=5)
        self.checkout_entry = DateEntry(input_frame, width=12, background='darkblue',
                                        foreground='white', borderwidth=2, date_pattern='yyyy-mm-dd')
        self.checkout_entry.set_date(day_after)
        self.checkout_entry.grid(row=2, column=1, sticky="w", pady=5)
        
        # Guests & Rooms
        ttk.Label(input_frame, text="Adults (คน):").grid(row=3, column=0, sticky="w", pady=5)
        self.adults_spins = ttk.Spinbox(input_frame, from_=1, to=20, width=5)
        self.adults_spins.set(2)
        self.adults_spins.grid(row=3, column=1, sticky="w", pady=5)
        
        ttk.Label(input_frame, text="Rooms (ห้อง):").grid(row=4, column=0, sticky="w", pady=5)
        self.rooms_spins = ttk.Spinbox(input_frame, from_=1, to=10, width=5)
        self.rooms_spins.set(1)
        self.rooms_spins.grid(row=4, column=1, sticky="w", pady=5)

        # --- Options Frame ---
        options_frame = ttk.LabelFrame(self.root, text="Options (ตัวเลือกเพิ่มเติม)", padding=10)
        options_frame.pack(fill="x", padx=15, pady=5)

        self.pause_on_error_var = tk.BooleanVar(value=True)
        self.pause_chk = ttk.Checkbutton(options_frame, text="Pause on Invalid Item (หยุดเมื่อเจอข้อมูลเสีย)", variable=self.pause_on_error_var)
        self.pause_chk.pack(anchor="w")
        
        # --- Action Frame ---
        action_frame = ttk.Frame(self.root)
        action_frame.pack(fill="x", padx=15, pady=5)
        
        self.start_btn = ttk.Button(action_frame, text="🚀 START SCRAPING", command=self.start_scraping_thread)
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 5), pady=5, ipady=5)

        self.resume_btn = ttk.Button(action_frame, text="▶️ RESUME", command=self.resume_scraping, state="disabled")
        self.resume_btn.pack(side="right", fill="x", expand=True, padx=(5, 0), pady=5, ipady=5)
        
        # --- Log Frame ---
        log_frame = ttk.LabelFrame(self.root, text="Log Output", padding=10)
        log_frame.pack(fill="both", expand=True, padx=15, pady=10)
        
        self.log_text = tk.Text(log_frame, height=12, font=('Consolas', 9))
        self.log_text.pack(fill="both", expand=True)
        
        # Redirect stdout
        sys.stdout = TextRedirector(self.log_text)

    def start_scraping_thread(self):
        self.start_btn.config(state="disabled")
        self.log_text.delete(1.0, tk.END)
        self.resume_event.clear() # Reset
        threading.Thread(target=self.run_scraper, daemon=True).start()

    def pause_callback(self):
        """Callback to handle pausing from the scraper thread"""
        self.resume_event.clear() # Ensure event is cleared
        self.root.after(0, lambda: self.resume_btn.config(state="normal", style="Accent.TButton")) # Enable resume button safely
        
        # Wait until set
        self.resume_event.wait()
        
        self.root.after(0, lambda: self.resume_btn.config(state="disabled")) # Disable resume button

    def resume_scraping(self):
        """Resume execution"""
        self.resume_event.set()

    def run_scraper(self):
        try:
            # Get params
            city_name = self.city_var.get()
            city_id = self.cities.get(city_name, 16056)
            
            checkin = self.checkin_entry.get_date().strftime('%Y-%m-%d')
            checkout = self.checkout_entry.get_date().strftime('%Y-%m-%d')
            adults = int(self.adults_spins.get())
            rooms = int(self.rooms_spins.get())
            pause_enabled = self.pause_on_error_var.get()
            
            print(f"--- Starting Task ---")
            print(f"Target: {city_name}")
            print(f"Dates: {checkin} - {checkout}")
            print(f"Pause on Error: {pause_enabled}")
            
            # Call Scraper
            data = scrape_agoda(city_id, checkin, checkout, adults, rooms, 
                                log_callback=print, 
                                pause_callback=self.pause_callback,
                                pause_enabled=pause_enabled)
            
            if data:
                df = pd.DataFrame(data)
                filename = f"agoda_hotels_{checkin}.csv"
                df.to_csv(filename, index=False, encoding='utf-8-sig')
                print(f"\n✅ SUCCESS! Files saved: {filename}")
                messagebox.showinfo("Success", f"Data saved to {filename}\nFound {len(data)} hotels.")
            else:
                print("\n❌ No data found.")
                messagebox.showwarning("Result", "No hotels found. Try changing dates or scrolling longer.")
                
        except Exception as e:
            print(f"\n❌ Error: {e}")
            messagebox.showerror("Error", str(e))
        finally:
            self.start_btn.config(state="normal")

if __name__ == "__main__":
    root = tk.Tk()
    app = AgodaApp(root)
    root.mainloop()
