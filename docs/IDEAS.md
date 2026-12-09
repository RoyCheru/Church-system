# Ideas (not in scope)

Parked so they are not lost. Nothing here is built without an explicit decision.

## From the brief ("Later")
- WhatsApp Cloud API (behind the existing messaging interface).
- M-Pesa Paybill reconciliation.
- QR check-in for members.
- Children check-in/out with pickup codes.
- Mobile app wrapper (Capacitor or Expo).
- Multi-church support (`church_settings` already isolates church config).
- Assistant Pastor role — just a new role created in the role editor; no code needed.

## Raised during planning
- OpenAPI spec generated from Pydantic schemas, and a generated typed client for the web app.
- Swahili UI translation.

- **Leaders message their own team** (Phase 8): let a department leader send SMS to their department only (department-scoped `messages.send`). Today sending is church-wide only.
- **WhatsApp channel** (mockup tab): the Messages screen is SMS-only for now.
