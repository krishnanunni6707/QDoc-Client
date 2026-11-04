# QDoc Control Engine — User Guide

QDoc Control Engine is a secure local desktop print gateway designed to link your web application smoothly with your local thermal or desktop printer architecture. It handles automatic silent printing tasks, configures secure workspace environments, and runs entirely on your local computer via a system tray utility.

> The previous Fernet/static-token licensing scheme is compromised and must not be reused. Phase 2 uses Ed25519-signed licenses instead.

---

## What Does This Software Do?

- **Seamless Print Spooling:** Connects your web dashboard instantly to any local printer without requiring manual PDF downloads or complex window setups.
- **System Tray Operation:** Operates efficiently in the background without taking up space on your desktop taskbar.
- **Ironclad Security Handshake:** Restricts connections exclusively to your verified web domain workspace to block malicious scripts from hijacking your printing equipment.
- **Local Tamper Protection:** Employs built-in asset validation checks to guarantee the local configuration stays safe and secure.

---

## Directory Setup

For the software to run successfully, make sure your application folder contains the following core files in the exact same directory layout:

```text
📁 QDoc App Directory/
│
├── 📄 qdoc_client.exe   (The main software application)
├── 📄 license.key       (The encrypted authorization file required for launch)
└── 📄 logo.png          (The software branding graphic element)

```
## How to Run the Application
### Launch the Engine:

Double-click qdoc_client.exe. The application will instantly verify the security assets in the background.

### Accessing the Application:

Once open, the application runs silently from your Windows System Tray (the collection of small icons near your clock in the bottom-right corner of the desktop).

To open the dashboard: Right-click the system tray logo and select "Open Control Dashboard".

### Linking Your Web Account Workspace:

Open the Control Dashboard.

Click "Link Account" in the sidebar navigation menu.

Enter your target web application URL (e.g., https://app.qdoc.io or http://localhost:3000) and click "Establish Secure Connection Rules".

Configuring Your Preferred Printer:

Click "Printer Profiles" in the sidebar navigation menu.

Choose your specific thermal or desktop printing hardware target from the dropdown list and click "Save As Preferred Printer".

### Exiting the App:
Clicking the X button on the control dashboard panel only hides the window back into the background tray. To shut the printing services down completely, right-click the system tray logo and select "Exit Application".

** Thank you!!**