# Priority System Implementation Guide

## 📋 Overview

This guide explains the **Notification Priority System** enhancement added to your UDP-based reliable group notification system.

---

## ✨ What Changed

### **New Packet Format**
```
OLD: TYPE|SEQ|DATA
NEW: TYPE|SEQ|PRIORITY|DATA
```

**Example Packets:**
```
ALERT|1|HIGH|Fire in Lab
ALERT|2|NORMAL|Cafeteria open tomorrow
ALERT|3|LOW|Maintenance scheduled
ACK|1|NORMAL|OK
```

---

## 🎯 Priority Levels

| Priority | Use Case | Color | Icon | Behavior |
|----------|----------|-------|------|----------|
| **HIGH** | Emergencies, Fire alerts, Urgent | 🔴 Red | 🔴 | Sent immediately, 3 beeps |
| **NORMAL** | Standard messages, Announcements | 🟡 Yellow | 🟡 | Default, queued if needed | 
| **LOW** | Non-urgent, FYI messages | 🔵 Cyan | 🔵 | Can wait, queued |

---

## 📁 Files Modified & Created

### **1. `protocol/packet_format.py`** (MODIFIED)
**Changes:**
- Added `PRIORITY_LEVELS` dictionary
- Updated `create_packet()` to accept priority parameter (defaults to "NORMAL")
- Updated `parse_packet()` to extract priority from packets
- Returns 4-tuple now: `(packet_type, seq, priority, data)`

**Key Functions:**
```python
# Create packet with priority
create_packet("ALERT", 1, "Message", "HIGH")

# Parse packet (now returns priority)
ptype, seq, priority, data = parse_packet(packet_bytes)
```

---

### **2. `server/priority_queue.py`** (NEW FILE)
**Purpose:** Manages message prioritization and queuing

**Key Functions:**
```python
enqueue_message(message, priority, seq)      # Add message to queue
dequeue_message()                             # Get next high-priority message
should_send_immediately(priority)             # Check if HIGH priority
get_queue_size()                              # Queue length
clear_queue()                                 # Clear all messages
```

**How it works:**
- HIGH priority → Bypass queue, send immediately
- NORMAL/LOW → Added to queue
- Queue sorted by priority (HIGH > NORMAL > LOW)

---

### **3. `server/reliability.py`** (MODIFIED)
**Changes:**
- `reliable_broadcast()` now accepts priority parameter
- Sends priority with each alert packet

**Updated Function:**
```python
def reliable_broadcast(server_socket, message, priority="NORMAL"):
    # Now includes priority in packet creation
    packet = create_packet("ALERT", seq_number, message, priority)
```

---

### **4. `server/server.py`** (MODIFIED)
**Changes:**
- Imports priority_queue module
- Updated `receive_messages()` to handle 4-tuple from parse_packet()
- Completely redesigned `send_alerts()` with priority selection

**New send_alerts() Flow:**
```
1. Display priority options (1=HIGH, 2=NORMAL, 3=LOW)
2. Get message from user
3. If HIGH → Send immediately (with message)
4. If NORMAL/LOW → Queue message
5. Dequeue and broadcast queued messages
```

**Example Output:**
```
--- Enter Alert ---
1. HIGH   (Emergency/Fire Alert)
2. NORMAL (Standard Message) [default]
3. LOW    (Low Urgency)
Select priority (1/2/3) [default=2]: 1
Enter ALERT: Fire on 3rd floor!
[URGENT] HIGH priority message - sending immediately!
[SEND ALERT] SEQ=1 | PRIORITY=HIGH | MSG=Fire on 3rd floor!
```

---

### **5. `client/client.py`** (MODIFIED)
**Changes:**
- Added color support with ANSI color codes
- Added `PRIORITY_DISPLAY` dictionary for formatted output
- Added `play_alert_sound()` function for HIGH priority beeps
- Updated `join_server()` to handle priority in packets
- Updated `receive_messages()` to:
  - Display colored priority labels
  - Play alert sounds for HIGH priority
  - Handle 4-tuple from parse_packet()

**Color Output Example:**
```
🔴 [HIGH PRIORITY] Fire Alert (SEQ=1)        ← Red, with beeps
🟡 [NORMAL] Cafeteria open (SEQ=2)           ← Yellow
🔵 [LOW] Scheduled maintenance (SEQ=3)       ← Cyan
```

---

### **6. `client/client_utils.py`** (MODIFIED)
**Changes:**
- Updated `send_ack()` to include priority ("NORMAL") in ACK packets

---

## 🚀 How to Use

### **Starting the System**

**Terminal 1: Start Server**
```bash
python -m server.server
```

**Terminal 2+: Start Clients**
```bash
python -m client.client
```

### **Sending Alerts with Priority**

At the server prompt, when you see:
```
--- Enter Alert ---
1. HIGH   (Emergency/Fire Alert)
2. NORMAL (Standard Message) [default]
3. LOW    (Low Urgency)
Select priority (1/2/3) [default=2]: 
```

**Examples:**
```
# Send HIGH priority message
Select priority (1/2/3) [default=2]: 1
Enter ALERT: Fire alarm - evacuate building!

# Send NORMAL priority (default)
Select priority (1/2/3) [default=2]: [press enter]
Enter ALERT: Lunch is ready in cafeteria

# Send LOW priority
Select priority (1/2/3) [default=2]: 3
Enter ALERT: Building will be closed tomorrow
```

### **Client Display**

Clients will see colored output:
```
🔴 [HIGH PRIORITY] Fire alarm - evacuate building! (SEQ=1)
🟡 [NORMAL] Lunch is ready in cafeteria (SEQ=2)
🔵 [LOW] Building will be closed tomorrow (SEQ=3)
```

**HIGH priority messages:**
- Display in RED
- Play 3 system beeps (📢📢📢)
- Grab immediate attention

---

## 💻 Code Examples

### **Example 1: How Server Handles Priorities**

```python
# Server code (server.py)
if should_send_immediately(priority):
    # HIGH priority - send immediately
    reliable_broadcast(server_socket, msg, priority)
else:
    # NORMAL/LOW - queue and process
    enqueue_message(msg, priority, 0)
    queued_msg = dequeue_message()
    if queued_msg:
        reliable_broadcast(server_socket, queued_msg['message'], queued_msg['priority'])
```

### **Example 2: How Client Displays Priorities**

```python
# Client code (client.py)
packet_type, seq, priority, message = parse_packet(data)

if packet_type == "ALERT":
    # Get display format (color + label)
    display_label, _, _ = PRIORITY_DISPLAY.get(priority, PRIORITY_DISPLAY["NORMAL"])
    
    # Print with colors
    print(f"\n{display_label} {message} (SEQ={seq})")
    
    # Alert sound for HIGH priority
    if priority == "HIGH":
        play_alert_sound(priority)
```

### **Example 3: Packet Format Evolution**

```python
# OLD format (before priority)
create_packet("ALERT", 1, "Fire Alert")
# → ALERT|1|Fire Alert

# NEW format (with priority)
create_packet("ALERT", 1, "Fire Alert", "HIGH")
# → ALERT|1|HIGH|Fire Alert
```

---

## 🔄 Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│                      SERVER SIDE                             │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  1. User selects priority (HIGH/NORMAL/LOW)                 │
│         ↓                                                    │
│  2. If HIGH → Send immediately                              │
│     If NORMAL/LOW → Queue message                            │
│         ↓                                                    │
│  3. Create packet: ALERT|SEQ|PRIORITY|DATA                  │
│         ↓                                                    │
│  4. Send to all clients via UDP                             │
│         ↓                                                    │
│  5. Wait for ACKs with timeout/retransmission               │
│                                                               │
└─────────────────────────────────────────────────────────────┘
                           ↓ UDP Network
┌─────────────────────────────────────────────────────────────┐
│                      CLIENT SIDE                             │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  1. Receive ALERT|SEQ|PRIORITY|DATA packet                  │
│         ↓                                                    │
│  2. Parse priority level                                     │
│         ↓                                                    │
│  3. Get display format (color + label)                      │
│         ↓                                                    │
│  4. Display with color: 🔴 [HIGH] Message                   │
│         ↓                                                    │
│  5. If HIGH → Play 3 beeps (alert sound)                    │
│         ↓                                                    │
│  6. Send ACK back to server                                 │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

---

## 🎨 Terminal Color Codes Used

```python
RED    = '\033[91m'   # HIGH priority
YELLOW = '\033[93m'   # NORMAL priority
CYAN   = '\033[96m'   # LOW priority
GREEN  = '\033[92m'   # Success messages
RESET  = '\033[0m'    # Reset to default
BOLD   = '\033[1m'    # Bold text
```

---

## 🔧 Customization Options

### **Change Priority Colors**
Edit `client/client.py`:
```python
class Colors:
    RED = '\033[91m'     # Change HIGH color
    YELLOW = '\033[93m'  # Change NORMAL color
    CYAN = '\033[96m'    # Change LOW color
```

### **Adjust Alert Beeps**
Edit `client/client.py`:
```python
# Change beep count for HIGH priority
def play_alert_sound(priority):
    if priority == "HIGH":
        for _ in range(5):  # Change from 3 to 5 beeps
            sys.stdout.write('\a')
```

### **Add Queue Processing Thread**
For future enhancement - process queued messages automatically instead of synchronously.

---

## ✅ Feature Checklist

- ✅ HIGH priority messages send immediately
- ✅ NORMAL/LOW messages queued
- ✅ Color-coded output (RED/YELLOW/CYAN)
- ✅ Alert sounds for HIGH priority (3 beeps)
- ✅ Modular priority_queue module
- ✅ Backward compatible packet parsing
- ✅ Clear server UI for priority selection
- ✅ Proper UDP-only implementation

---

## 🧪 Testing Scenarios

### **Test 1: HIGH Priority Message**
```
Server: "1" → "Fire in building!"
Client: 🔴 [HIGH PRIORITY] Fire in building! (with beeps)
```

### **Test 2: Mixed Priorities**
```
Server: "1" → "Emergency!"
Server: "2" → "Meeting at 3pm"
Server: "3" → "Happy birthday tomorrow"

Client sees in order (color-coded):
🔴 [HIGH PRIORITY] Emergency! (SEQ=1)
🟡 [NORMAL] Meeting at 3pm (SEQ=2)
🔵 [LOW] Happy birthday tomorrow (SEQ=3)
```

### **Test 3: Multiple Clients**
- All clients receive all priorities correctly
- ACKs processed for each message
- Retransmission works for missing ACKs

---

## 📝 Summary of Modifications

| File | Type | Change | Lines |
|------|------|--------|-------|
| `protocol/packet_format.py` | MODIFIED | Support priority in packets | +10 |
| `server/priority_queue.py` | NEW | Priority queue management | +70 |
| `server/reliability.py` | MODIFIED | Accept priority in broadcast | +1 |
| `server/server.py` | MODIFIED | Priority selection UI + import | +25 |
| `client/client.py` | MODIFIED | Colors + alert sounds + priority display | +35 |
| `client/client_utils.py` | MODIFIED | Priority in ACK packets | +0 |

**Total Addition:** ~140 lines of code (very lightweight!)

---

## 🎓 For Your Viva/Interview

**Key Points to Explain:**

1. **Why Priority System?**
   - Emergency alerts need immediate delivery
   - Real-world messaging systems need differentiation
   - More realistic than simple broadcasting

2. **How HIGH messages bypass queue?**
   - `should_send_immediately()` checks priority
   - HIGH priority calls `reliable_broadcast()` directly
   - Others enter priority queue first

3. **How does queuing work?**
   - `priority_queue.py` maintains sorted list
   - Sorted by PRIORITY_LEVELS: HIGH(0) > NORMAL(1) > LOW(2)
   - Dequeue processes next message

4. **Color Implementation?**
   - ANSI escape codes for terminal colors
   - Different colors for each priority level
   - Easy to add/modify in `Colors` class

5. **Alert Sounds?**
   - System bell character (`\a`) for beeps
   - Only for HIGH priority (3 beeps)
   - Can extend to actual .wav files

6. **Backward Compatibility?**
   - Old code doesn't break
   - Priority defaults to "NORMAL"
   - Packet parsing handles both formats

---

## 🚀 Future Enhancements

1. **Message Expiry:** Remove LOW priority messages after TTL
2. **Priority Escalation:** Retry as NORMAL/HIGH if delivery fails
3. **Sound Files:** Use `playsound` library for custom alert tones
4. **Message History:** Store received messages with priority
5. **Async Queue:** Process queued messages in background thread
6. **Statistics:** Track delivery by priority level

---

**Happy Coding! 🎉**
