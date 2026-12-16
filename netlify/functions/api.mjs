// API de la caisse : lecture publique, écriture protégée par mot de passe.
// Les données sont stockées dans Netlify Blobs (aucune base externe).
import { getStore } from "@netlify/blobs";

export const config = { path: "/api/*" };

const SEED = {
  title: "صندوق الشباب المقيمين",
  subtitle: "زاوية سيدي فاتح · الطريقة القادرية البودشيشية",
  currency: "DH",
  members: [
    { id: "m1", name: "المنصوري عبد الله", group: "المجموعة الأولى", active: true },
    { id: "m2", name: "السبعي عبد الرحيم", group: "المجموعة الأولى", active: true },
    { id: "m3", name: "برهيش عبد المجيد", group: "المجموعة الثانية", active: true },
    { id: "m4", name: "لصماد عبد الله", group: "المجموعة الثانية", active: true },
    { id: "m5", name: "منضور الحسان", group: "المجموعة الثالثة", active: true },
    { id: "m6", name: "أشباني حمزة", group: "المجموعة الثالثة", active: true },
    { id: "m7", name: "جمال الأشقر", group: "أمين الصندوق", active: true },
  ],
  rules: [
    { id: "fajr", label: "عدم الاستيقاظ لصلاة الفجر", amount: 2 },
    { id: "nadafa", label: "عدم القيام بالنظافة (على المجموعة)", amount: 10 },
  ],
  cats: {
    expense: ["الخبز", "مواد النظافة", "الغاز", "الماء والكهرباء", "المطبخ والتغذية", "أخرى"],
    income: ["مساهمة", "تبرع", "أخرى"],
  },
  tx: [
    { id: "t0", kind: "opening", amount: 560, note: "رصيد الصندوق عند البداية", date: "2026-12-14", ts: 1797272700000 },
    { id: "t1", kind: "penalty", member: "m4", amount: 2, note: "غرامة متبقية", date: "2026-12-14", ts: 1797272700001 },
    { id: "t2", kind: "penalty", member: "m1", amount: 5, note: "غرامة متبقية", date: "2026-12-14", ts: 1797272700002 },
    { id: "t3", kind: "penalty", member: "m3", amount: 5.5, note: "غرامة متبقية", date: "2026-12-14", ts: 1797272700003 },
  ],
};

const KINDS = ["opening", "penalty", "payment", "expense", "income"];
const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
const str = (v, max = 200) => String(v ?? "").trim().slice(0, max);
const num = (v) => {
  const n = Math.round(Number(v) * 100) / 100;
  if (!Number.isFinite(n) || n < 0 || n > 1e7) throw new Error("مبلغ غير صالح");
  return n;
};
const isDate = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s);
const uid = (p) => p + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);

function cleanTx(t) {
  if (!KINDS.includes(t.kind)) throw new Error("نوع غير صالح");
  if (!isDate(t.date)) throw new Error("تاريخ غير صالح");
  return {
    id: uid("t"),
    kind: t.kind,
    member: str(t.member, 40),
    amount: num(t.amount),
    rule: str(t.rule, 40),
    cat: str(t.cat, 60),
    note: str(t.note),
    date: t.date,
    ts: Date.now(),
  };
}

function apply(data, type, p) {
  switch (type) {
    case "addTx": {
      const list = Array.isArray(p) ? p : [p];
      if (!list.length || list.length > 60) throw new Error("عدد العمليات غير صالح");
      data.tx.push(...list.map(cleanTx));
      break;
    }
    case "deleteTx":
      data.tx = data.tx.filter((t) => t.id !== p);
      break;
    case "setMembers":
      data.members = p.map((m) => ({
        id: str(m.id, 40) || uid("m"),
        name: str(m.name, 80),
        group: str(m.group, 80),
        active: m.active !== false,
      })).filter((m) => m.name);
      break;
    case "setRules":
      data.rules = p.map((r) => ({ id: str(r.id, 40) || uid("r"), label: str(r.label, 120), amount: num(r.amount) }))
        .filter((r) => r.label);
      break;
    case "setCats":
      data.cats = {
        expense: (p.expense || []).map((c) => str(c, 60)).filter(Boolean),
        income: (p.income || []).map((c) => str(c, 60)).filter(Boolean),
      };
      break;
    case "setInfo":
      data.title = str(p.title, 80) || data.title;
      data.subtitle = str(p.subtitle, 120);
      break;
    case "restore":
      if (!p || !Array.isArray(p.tx) || !Array.isArray(p.members)) throw new Error("ملف غير صالح");
      Object.assign(data, p);
      break;
    default:
      throw new Error("عملية غير معروفة");
  }
}

export default async (req) => {
  const store = getStore({ name: "caisse", consistency: "strong" });
  const route = new URL(req.url).pathname.replace(/^\/api\/?/, "");

  let data = await store.get("data", { type: "json" });
  if (!data) {
    data = structuredClone(SEED);
    await store.setJSON("data", data);
  }

  if (req.method === "GET" && route === "data") return json(data);

  const ADMIN = (globalThis.Netlify?.env.get("ADMIN_PASSWORD") ?? process.env.ADMIN_PASSWORD) || "";
  if (!ADMIN) return json({ error: "ADMIN_PASSWORD غير مُعرّف في إعدادات Netlify" }, 500);
  if ((req.headers.get("x-admin-password") || "") !== ADMIN) return json({ error: "كلمة السر غير صحيحة" }, 401);

  if (route === "login") return json({ ok: true });

  if (req.method === "POST" && route === "action") {
    try {
      const { type, payload } = await req.json();
      apply(data, type, payload);
      data.updatedAt = new Date().toISOString();
      await store.setJSON("data", data);
      return json(data);
    } catch (e) {
      return json({ error: e.message || "خطأ" }, 400);
    }
  }
  return json({ error: "غير موجود" }, 404);
};
