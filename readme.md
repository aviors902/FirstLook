# Wedding Gallery
---
## Features

- **Token-based access:** Protects gallery content from unauthorized access.
- **QR Code generation:** Quickly share gallery links with guests.
- **Admin dashboard:** Manage access token or generate new QR codes
- **Photo uploads:** Guests can upload photos easily (supports multiple images at once).

---

## Setup

1. **Clone the repository**

2. **Build the Docker image**
```bash
docker build -t wedding-gallery .
```

3. **Modify the docker-compose.yml**

4. **Run the container**
```bash
docker compose up -d
```

---

## Configuration

1. Navigate to http://WEBSERVER_IP:8000/admin/login and enter the default credentials:  
   **Username:** admin  
   **Password:** password

2. You will be prompted to change the password on your first login

3. When redirected to the administrator panel, enter a custom access password and click ***Update Password***

4. Navigate to the homepage (http://WEBSERVER_IP:8000/) and login using the newly set password



