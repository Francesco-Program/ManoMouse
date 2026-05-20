import cv2
import mediapipe as mp
import math
import threading
import time
import ctypes
import os
import sys

# --- Costanti Windows ---
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120

def move_mouse(x, y):
    ctypes.windll.user32.SetCursorPos(int(x), int(y))

def mouse_down():
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)

def mouse_up():
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

def right_click():
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
    time.sleep(0.01)
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)

def scroll_mouse(direction):
    val = WHEEL_DELTA if direction == 1 else -WHEEL_DELTA
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, val & 0xFFFFFFFF, 0)


class WebcamStream:
    def __init__(self, src=0):
        self.stream = cv2.VideoCapture(src)
        self.stream.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        self.stream.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        self.grabbed, self.frame = self.stream.read()
        self.started = False
        self.read_lock = threading.Lock()

    def start(self):
        if self.started: return self
        self.started = True
        self.thread = threading.Thread(target=self.update, args=())
        self.thread.daemon = True
        self.thread.start()
        return self

    def update(self):
        while self.started:
            grabbed, frame = self.stream.read()
            if grabbed:
                with self.read_lock:
                    self.grabbed = grabbed
                    self.frame = frame

    def read(self):
        with self.read_lock:
            frame = self.frame.copy() if self.frame is not None else None
            grabbed = self.grabbed
        return grabbed, frame

    def stop(self):
        self.started = False
        self.stream.release()


screen_width = ctypes.windll.user32.GetSystemMetrics(0)

virtual_left = ctypes.windll.user32.GetSystemMetrics(76)
virtual_top = ctypes.windll.user32.GetSystemMetrics(77)
virtual_w = ctypes.windll.user32.GetSystemMetrics(78)
virtual_h = ctypes.windll.user32.GetSystemMetrics(79)

mp_hands = mp.solutions.hands
hands = mp_hands.Hands(
    max_num_hands=1, 
    model_complexity=1, 
    min_detection_confidence=0.75, 
    min_tracking_confidence=0.75
)

smooth_x, smooth_y = 0, 0
smoothing = 3.5 
deadzone = 3

is_dragging = False
click_anchor_x, click_anchor_y = 0, 0
drag_threshold = 30

last_right_click_time = 0
last_scroll_time = 0

# Buffer per rilevare il saluto (Wave)
wave_history = []

window_name = "ManoMouse HUD"
cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
cv2.setWindowProperty(window_name, cv2.WND_PROP_TOPMOST, 1) 
cv2.resizeWindow(window_name, 240, 180)
cv2.moveWindow(window_name, screen_width - 240 - 40, 40)

vs = WebcamStream(src=0).start()
print("ManoMouse Definitivo! Muovi per usare, Saluta per uscire.")

while True:
    success, img = vs.read()
    if not success or img is None:
        time.sleep(0.001)
        continue

    img = cv2.flip(img, 1)
    h_img, w_img, _ = img.shape
    
    img_blurred = cv2.GaussianBlur(img, (5, 5), 0)
    img_rgb = cv2.cvtColor(img_blurred, cv2.COLOR_BGR2RGB)
    results = hands.process(img_rgb)

    color_idle = (242, 201, 76)   
    color_click = (79, 79, 245)   
    color_scroll = (84, 212, 103) 
    color_right = (224, 86, 178)  
    
    current_color = color_idle
    status_text = "PRONTO"

    if results.multi_hand_landmarks:
        for hand_landmarks in results.multi_hand_landmarks:
            center_mcp = hand_landmarks.landmark[9] 
            
            idx_tip = hand_landmarks.landmark[8]
            idx_pip = hand_landmarks.landmark[6]
            thumb_tip = hand_landmarks.landmark[4]
            mid_tip = hand_landmarks.landmark[12]
            mid_pip = hand_landmarks.landmark[10]
            ring_tip = hand_landmarks.landmark[16]
            ring_pip = hand_landmarks.landmark[14]
            pinky_tip = hand_landmarks.landmark[20]
            pinky_pip = hand_landmarks.landmark[18]

            # --- SISTEMA WAVE (SALUTO) ---
            # Registriamo gli ultimi 15 movimenti orizzontali
            wave_history.append(center_mcp.x)
            if len(wave_history) > 15:
                wave_history.pop(0)

            # --- STATO DELLE DITA ---
            pinch_dist = math.hypot(idx_tip.x - thumb_tip.x, idx_tip.y - thumb_tip.y)
            is_pinching = pinch_dist < 0.045  

            is_idx_open = idx_tip.y < idx_pip.y
            is_mid_open = mid_tip.y < mid_pip.y
            is_ring_open = ring_tip.y < ring_pip.y
            is_pinky_open = pinky_tip.y < pinky_pip.y

            is_v_sign = is_idx_open and is_mid_open and not is_ring_open and not is_pinky_open
            is_rock_sign = is_idx_open and not is_mid_open and not is_ring_open and is_pinky_open
            
            # Condizione Mano Completamente Aperta
            is_all_open = is_idx_open and is_mid_open and is_ring_open and is_pinky_open

            # CONTROLLO SALUTO: Mano aperta e movimento rapido a destra/sinistra
            if is_all_open and len(wave_history) == 15:
                wave_span = max(wave_history) - min(wave_history)
                if wave_span > 0.15:  # Se la mano ha coperto uno spazio visivo ampio velocemente
                    status_text = "ARRIVEDERCI!"
                    current_color = (0, 0, 255) # Rosso uscita
                    
                    # Mostra il messaggio di uscita e chiudi
                    overlay = img.copy()
                    cv2.rectangle(overlay, (0, 0), (w_img, 24), (25, 25, 25), cv2.FILLED)
                    cv2.addWeighted(overlay, 0.4, img, 0.6, 0, img)
                    cv2.putText(img, f"MODE: {status_text}", (8, 16), 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.4, current_color, 1, cv2.LINE_AA)
                    cv2.imshow(window_name, img)
                    cv2.waitKey(800) # Aspetta quasi 1 secondo per farti leggere il saluto
                    
                    vs.stop()
                    cv2.destroyAllWindows()
                    sys.exit() # Modificato qui: sys.exit() per la piena compatibilità con l'eseguibile

            # Mappatura e Movimento
            norm_x = (center_mcp.x - 0.35) / (0.65 - 0.35)
            norm_y = (center_mcp.y - 0.35) / (0.65 - 0.35)
            norm_x = max(0.0, min(1.0, norm_x))
            norm_y = max(0.0, min(1.0, norm_y))

            target_x = virtual_left + (norm_x * virtual_w)
            target_y = virtual_top + (norm_y * virtual_h)

            next_x = smooth_x + (target_x - smooth_x) / smoothing
            next_y = smooth_y + (target_y - smooth_y) / smoothing

            if math.hypot(next_x - smooth_x, next_y - smooth_y) > deadzone:
                smooth_x = next_x
                smooth_y = next_y

            current_time = time.time()

            # --- ESECUZIONE AZIONI ---
            if is_pinching:
                current_color = color_click
                status_text = "CLICK"
                if not is_dragging:
                    mouse_down()
                    is_dragging = True
                    click_anchor_x, click_anchor_y = smooth_x, smooth_y
                
                drag_dist = math.hypot(target_x - click_anchor_x, target_y - click_anchor_y)
                if drag_dist > drag_threshold:
                    move_mouse(smooth_x, smooth_y)
                    status_text = "DRAG"
                else:
                    move_mouse(click_anchor_x, click_anchor_y)
            
            elif is_v_sign:
                current_color = color_scroll
                if is_dragging:
                    mouse_up()
                    is_dragging = False
                
                move_mouse(smooth_x, smooth_y)
                
                # --- SCROLL PIU' VELOCE ---
                if current_time - last_scroll_time > 0.03: # Era 0.08
                    if norm_y < 0.40:
                        scroll_mouse(1)
                        status_text = "SCROLL SU"
                        last_scroll_time = current_time
                    elif norm_y > 0.60:
                        scroll_mouse(-1)
                        status_text = "SCROLL GIU"
                        last_scroll_time = current_time
                    else:
                        status_text = "SCROLL"
            
            elif is_rock_sign:
                current_color = color_right
                status_text = "DESTRO"
                if is_dragging:
                    mouse_up()
                    is_dragging = False
                if current_time - last_right_click_time > 0.6:
                    right_click()
                    last_right_click_time = current_time
            
            else:
                current_color = color_idle
                status_text = "CURSORE"
                if is_dragging:
                    mouse_up()
                    is_dragging = False
                move_mouse(smooth_x, smooth_y)

            # Disegna la mano
            cx_mcp, cy_mcp = int(center_mcp.x * w_img), int(center_mcp.y * h_img)
            cv2.circle(img, (cx_mcp, cy_mcp), 6, current_color, cv2.FILLED)
            for lm in [idx_tip, thumb_tip, mid_tip, pinky_tip]:
                cx, cy = int(lm.x * w_img), int(lm.y * h_img)
                cv2.circle(img, (cx, cy), 4, current_color, 2)

    else:
        if is_dragging:
            mouse_up()
            is_dragging = False

    # HUD Superiore
    overlay = img.copy()
    cv2.rectangle(overlay, (0, 0), (w_img, 24), (25, 25, 25), cv2.FILLED)
    cv2.addWeighted(overlay, 0.4, img, 0.6, 0, img)
    cv2.putText(img, f"MODE: {status_text}", (8, 16), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, current_color, 1, cv2.LINE_AA)

    cv2.imshow(window_name, img)
    
    # Rimane comunque 'q' come opzione di sicurezza per chiudere da tastiera
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

vs.stop()
cv2.destroyAllWindows()