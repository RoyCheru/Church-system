/** Demo accounts from `flask seed-demo` (development data only). */
export const DEMO_PASSWORD = "Demo-pass-2026";

export type DemoRole = {
  role: string;
  login: string;
  home: string;
  /** Desktop sidebar labels, in order. */
  sidebar: string[];
};

const CHURCH_WIDE = [
  "Dashboard",
  "Members",
  "Gate Register",
  "Attendance",
  "Departments",
  "Follow-up",
  "Reports",
];

export const DEMO_ROLES: DemoRole[] = [
  {
    role: "Bishop",
    login: "bishop@demo.bhma.test",
    home: "/dashboard",
    sidebar: [...CHURCH_WIDE, "Finance", "Messages", "Forms", "Events", "Settings"],
  },
  {
    role: "Secretary",
    login: "secretary@demo.bhma.test",
    home: "/dashboard",
    sidebar: [...CHURCH_WIDE, "Messages", "Forms", "Events"],
  },
  {
    role: "Department Leader",
    login: "leader@demo.bhma.test",
    home: "/dashboard",
    sidebar: [...CHURCH_WIDE, "Events"],
  },
  {
    role: "Assistant Department Leader",
    login: "0711000004",
    home: "/dashboard",
    sidebar: [...CHURCH_WIDE, "Events"],
  },
  { role: "Gate Usher", login: "0711 000 005", home: "/gate", sidebar: ["Gate Register"] },
  {
    role: "Gate Usher (phone only)",
    login: "+254711000006",
    home: "/gate",
    sidebar: ["Gate Register"],
  },
  {
    role: "Treasurer",
    login: "treasurer@demo.bhma.test",
    home: "/finance",
    sidebar: ["Finance", "Settings"],
  },
  {
    role: "Super Admin",
    login: "admin@demo.bhma.test",
    home: "/settings",
    sidebar: ["Members", "Settings"],
  },
];
