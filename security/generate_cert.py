import os

def generate_server_certificate():
    print("[INFO] Generating server certificate inside /security folder...")

    os.system(
        "openssl req -newkey rsa:2048 -nodes "
        "-keyout security/server.key "
        "-x509 -days 365 "
        "-out security/server.crt "
        "-subj \"/C=IN/ST=Karnataka/L=Bangalore/O=StudentProject/CN=localhost\""
    )

    print("[DONE] Certificates saved in /security folder")


if __name__ == "__main__":
    generate_server_certificate()