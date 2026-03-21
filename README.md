# Reliable Group Notification System

## 📌 Overview
This project implements a reliable group notification system using UDP sockets, enhanced with a custom reliability protocol and secure communication using SSL/TLS.

---

## 🧠 Features

- Multi-client notification system
- Custom protocol (TYPE | SEQ | DATA)
- Reliable data transfer over UDP
- Acknowledgement (ACK) mechanism
- Timeout and retransmission
- UDP-based JOIN handshake
- Performance evaluation metrics

---

## 🏗️ Architecture

- UDP → All communication (JOIN, ALERT, ACK)
- Reliability Layer → Sequence numbers, ACKs, retransmission
- Custom Protocol → TYPE | SEQ | DATA format

---

## 📦 Folder Structure

server/ → Server-side logic  
client/ → Client implementation  
protocol/ → Packet format  
security/ → SSL certificates  
performance/ → Testing and metrics  

---

## 🚀 How to Run

### Step 1: Generate Certificates
```bash
cd security
python generate_certs.py