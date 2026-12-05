import { useState, useRef, useEffect, useMemo } from "react";
import { Sun, Moon, Bell, Search, Activity, ArrowUpRight, ArrowLeft, Users, Stethoscope, Sparkles, Pill, FlaskConical, MessageSquare, FileText, ShieldCheck, Clock3, DollarSign, Repeat, TrendingUp, Package, HeartPulse, BedDouble, Wrench, CalendarClock, X } from "lucide-react";
import logoUrl from "./assets/55d9576ebcfb89df-gottcured_logo_transparente.png";
import { ResponsiveContainer, BarChart, CartesianGrid, XAxis, YAxis, Tooltip, Bar, PieChart, Pie, Cell, AreaChart, Area } from "recharts";
import { AiMode } from "./components/AiMode";
import { ChartCard } from "./components/ChartCard";
import { Kpi } from "./components/Kpi";
import { ProfileMenu } from "./components/ProfileMenu";
import { Section } from "./components/Section";
import { Topbar } from "./components/Topbar";
import { PAGE_DATA, PREDICTIVE_ALERTS, onlyDigits } from "./data/clinica";
import { COLORS, GLOBAL_AI, INITIAL_ALERTS, SECTORS, SECTOR_DETAILS, money, norm, tipStyle } from "./data/comum";
import { isAllSectorsQuery, pickSuggestions, sectorIdForQuery } from "./lib/comum";
import { AtendimentoModule } from "./modules/clinica/atendimento/index";
import { ContinuityModule } from "./modules/clinica/continuidade/index";
import { EquipeProdutividadeModule } from "./modules/clinica/equipe-produtividade/index";
import { FinancasClinicaModule } from "./modules/clinica/financas/index";
import { InsumosClinicaModule } from "./modules/clinica/insumos/index";
import { PatientsModule } from "./modules/clinica/pacientes/index";
import { PrescricaoModule } from "./modules/clinica/prescricao/index";
import { ProcedimentosEstruturaModule } from "./modules/clinica/procedimentos-estrutura/index";
import { RelatoriosVisualizacaoModule } from "./modules/clinica/relatorios/index";
import { SugestoesGestorModule } from "./modules/clinica/sugestoes-gestor/index";
import { AnaliseResultadosModule } from "./modules/laboratorio/analise-resultados/index";
import { CatalogoExamesModule } from "./modules/laboratorio/catalogo-exames/index";
import { ColetaAmostrasModule } from "./modules/laboratorio/coleta-amostras/index";
import { EntregaResultadosModule } from "./modules/laboratorio/entrega-resultados/index";
import { FinancasLaboratorioModule } from "./modules/laboratorio/financas/index";
import { ControleInsumosLabModule } from "./modules/laboratorio/insumos-reagentes/index";
import { IntegracaoLabModule } from "./modules/laboratorio/integracao/index";
import { PedidoAgendamentoModule } from "./modules/laboratorio/pedido-agendamento/index";
import { LabOrdersModule } from "./modules/laboratorio/pedidos-exames/index";
import { ControleQualidadeModule } from "./modules/laboratorio/qualidade/index";
import { RelatoriosLabModule } from "./modules/laboratorio/relatorios/index";
import { SegurancaLabModule } from "./modules/laboratorio/seguranca/index";
import { TempoProdutividadeModule } from "./modules/laboratorio/tempo-produtividade/index";
import { WhatsAppLabModule } from "./modules/laboratorio/whatsapp/index";
import { alertsApi, logout, patientsApi, preferencesApi, refreshSession, setOnAuthExpired, type AuthSession } from "./services/api";
import { LoginScreen } from "./components/LoginScreen";
import { type Patient, type PredictiveAlert } from "./types/clinica";
import { type AiSuggestion, type View } from "./types/comum";

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [authSession, setAuthSession] = useState<AuthSession | null>(null);
  useEffect(() => {
    setOnAuthExpired(() => setAuthSession(null));
    refreshSession().then(session => setAuthSession(session)).finally(() => setAuthReady(true));
    return () => setOnAuthExpired(null);
  }, []);
  async function signOut() { await logout(); setAuthSession(null); }

  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [view, setView] = useState<View>({ kind: "home" });
  const [query, setQuery] = useState("");
  const [homeQuery, setHomeQuery] = useState("");
  const [filter, setFilter] = useState("Todos");
  const [alerts, setAlerts] = useState(INITIAL_ALERTS);
  const [readIds, setReadIds] = useState<Set<string>>(new Set());
  const [snoozed, setSnoozed] = useState<Set<string>>(new Set());
  const [bellOpen, setBellOpen] = useState(false);
  const [severity, setSeverity] = useState("Todas");
  const [sectorFilter, setSectorFilter] = useState("Todos");
  const [alertSearch, setAlertSearch] = useState("");
  const [alertGroup, setAlertGroup] = useState<"todos" | "previsoes">("todos");
  const [alertKindFilter, setAlertKindFilter] = useState("Todos");
  const [ignoredIds, setIgnoredIds] = useState<Set<string>>(new Set());
  const [resolvedIds, setResolvedIds] = useState<Set<string>>(new Set());
  const [predictiveDone, setPredictiveDone] = useState<Set<string>>(new Set());
  const [predictiveChoice, setPredictiveChoice] = useState<Record<string, string>>({});
  const [toast, setToast] = useState("");
  const [notice, setNotice] = useState("");
  const [searchHistory, setSearchHistory] = useState<string[]>([]);
  const [historySaving, setHistorySaving] = useState(true);
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<string | null>(null);

  async function saveProfile(patch: { historySaving?: boolean }) {
    const value = { historySaving: patch.historySaving !== undefined ? patch.historySaving : historySaving };
    try {
      await preferencesApi.set("profile", value);
      if (patch.historySaving !== undefined) setHistorySaving(patch.historySaving);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Não foi possível salvar a preferência.");
    }
  }
  const [saving, setSaving] = useState(false);
  const [aiCycle, setAiCycle] = useState(0);
  const [preventiva, setPreventiva] = useState(72);
  const [equipe, setEquipe] = useState(9);
  const [investimento, setInvestimento] = useState(120);
  const [sectorTab, setSectorTab] = useState("Visão geral");
  const toastTimer = useRef<number | null>(null);

  useEffect(() => {
    if (!authSession) return;
    let alive = true;
    (async () => {
      try {
        const data = await preferencesApi.get("profile");
        if (alive && typeof data.value?.historySaving === "boolean") setHistorySaving(data.value.historySaving as boolean);
      } catch (error) {
        if (alive) setNotice(error instanceof Error ? error.message : "Falha ao carregar preferências.");
      }
    })();
    return () => { alive = false; };
  }, [authSession]);

  useEffect(() => {
    if (!authSession) return;
    let alive = true;
    (async () => {
      try {
        const rows = await alertsApi.list();
        if (!alive) return;
        const read = new Set<string>();
        const snooze = new Set<string>();
        const ignored = new Set<string>();
        const resolved = new Set<string>();
        const done = new Set<string>();
        for (const row of rows) {
          if (row.status === "read") read.add(row.alert_id);
          if (row.status === "snoozed") snooze.add(row.alert_id);
          if (row.status === "ignored") ignored.add(row.alert_id);
          if (row.status === "resolved") resolved.add(row.alert_id);
          if (row.status === "done") done.add(row.alert_id);
        }
        setReadIds(read);
        setSnoozed(snooze);
        setIgnoredIds(ignored);
        setResolvedIds(resolved);
        setPredictiveDone(done);
      } catch (error) {
        if (alive) setNotice(error instanceof Error ? error.message : "Falha ao carregar alertas.");
      }
    })();
    return () => { alive = false; };
  }, [authSession]);

  useEffect(() => {
    if (!authSession) return;
    let alive = true;
    (async () => {
      try {
        const data = await patientsApi.list();
        if (alive) setPatients(data);
      } catch (error) {
        if (alive) setNotice(error instanceof Error ? error.message : "Falha ao carregar pacientes.");
      }
    })();
    return () => { alive = false; };
  }, [authSession]);

  async function addPatient(patient: Patient) {
    try {
      const saved = await patientsApi.create(patient);
      setPatients(prev => [...prev, saved]);
      setNotice(`Paciente ${saved.name} cadastrado no servidor.`);
      return saved;
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Não foi possível cadastrar o paciente.");
      throw error;
    }
  }

  async function updatePatient(patient: Patient) {
    try {
      const saved = await patientsApi.update(patient);
      setPatients(prev => prev.map(item => item.id === saved.id ? saved : item));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Não foi possível atualizar o paciente.");
      throw error;
    }
  }

  useEffect(() => {
    const t = window.setTimeout(() => { setAlerts((p) => p.some((a) => a.id === "a9") ? p : [{ id: "a9", title: "Reagente do analisador abaixo do nível ideal", sector: "Laboratório", severity: "Alto", time: "agora", detail: "Nível de reagente abaixo do ideal. Reposição programada antes da próxima leva de exames.", equipment: "Analisador L-01" }, ...p]); setToast("Novo alerta: reagente do analisador abaixo do nível ideal."); }, 14000);
    return () => window.clearTimeout(t);
  }, []);
  useEffect(() => { if (!toast) return; const t = window.setTimeout(() => setToast(""), 6000); return () => window.clearTimeout(t); }, [toast]);

  const unread = alerts.filter((a) => !readIds.has(a.id) && !snoozed.has(a.id)).length;

  async function persistAlert(alertId: string, status: "read" | "snoozed" | "open" | "ignored" | "resolved" | "done"): Promise<boolean> {
    setSaving(true);
    try {
      await alertsApi.set(alertId, status);
      setNotice(status === "read" ? "Alerta marcado como lido." : status === "snoozed" ? "Alerta adiado para o próximo turno." : status === "ignored" ? "Previsão ignorada." : status === "resolved" ? "Previsão marcada como resolvida." : status === "done" ? "Ação da previsão registrada como feita." : "Alerta reaberto.");
      return true;
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Não foi possível salvar o estado do alerta.");
      return false;
    } finally {
      setSaving(false);
    }
  }
  async function markRead(id: string) { if (await persistAlert(id, "read")) { setReadIds(s => new Set(s).add(id)); setSnoozed(s => { const next = new Set(s); next.delete(id); return next; }); } }
  async function snooze(id: string) { if (await persistAlert(id, "snoozed")) setSnoozed(s => new Set(s).add(id)); }
  async function markAll() {
    setSaving(true);
    const pending = alerts.filter(alert => !readIds.has(alert.id));
    let saved = 0;
    try {
      for (const alert of pending) {
        await alertsApi.set(alert.id, "read");
        saved += 1;
      }
      setReadIds(new Set(alerts.map(alert => alert.id)));
      setNotice(`Todos os ${saved} alertas foram marcados como lidos.`);
    } catch (error) {
      setNotice(`Salvos: ${saved} de ${pending.length}. ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setSaving(false);
    }
  }

  function doSearch(q: string) { const value = q.trim(); if (!value) return; setQuery(value); if (historySaving) setSearchHistory((p) => [value, ...p.filter((h) => h.toLowerCase() !== value.toLowerCase())].slice(0, 5)); setView({ kind: "results", query: value }); window.scrollTo({ top: 0 }); }
  function goSector(id: string) { setView({ kind: "sector", id }); setSectorTab("Visão geral"); setBellOpen(false); window.scrollTo({ top: 0 }); }
  function goHome() { setView({ kind: "home" }); setBellOpen(false); setHomeQuery(""); window.scrollTo({ top: 0 }); }
  function openPatient(id: string) { setSelectedPatientId(id); setSectorTab("Cadastro de Pacientes"); setView({ kind: "sector", id: "clinica" }); setBellOpen(false); window.scrollTo({ top: 0 }); }

  const results = useMemo(() => {
    if (view.kind !== "results") return [];
    const q = view.query.toLowerCase();
    const pool = [
      { cat: "Setores", title: "Clínica — consultas, agendamentos e satisfação", url: "gottcured.com.br / clinica", desc: "312 consultas no dia, absenteísmo de 7,1% e satisfação de 4,7 de 5. Fila de 18 pessoas aguardando.", sector: "clinica" },
      { cat: "Equipamentos", title: "Ultrassom U-02 — calibração e histórico", url: "gottcured.com.br / equipamentos / ultrassom-u-02", desc: "Calibração próxima do prazo. Verificação programada antes do pico de consultas da Clínica.", sector: "clinica" },
      { cat: "Agendamentos", title: "Agendamentos da Clínica e absenteísmo", url: "gottcured.com.br / clinica / agendamentos", desc: "298 agendamentos para amanhã. Confirmação reforçada para reduzir faltas.", sector: "clinica" },
      { cat: "Chamados", title: "Chamados da Clínica e tempo de resposta", url: "gottcured.com.br / chamados / clinica", desc: "7 chamados abertos, com baixa complexidade. Maior concentração em calibração e fluxo.", sector: "clinica" },
      { cat: "Setores", title: "Laboratório — exames, paradas e reagendados", url: "gottcured.com.br / laboratorio", desc: "1.284 exames no dia, 18 reagendados e 2 equipamentos parados. Autoclave A-03 com preventiva em 48 horas.", sector: "laboratorio" },
      { cat: "Equipamentos", title: "Autoclave A-03 — preventiva e histórico", url: "gottcured.com.br / equipamentos / autoclave-a-03", desc: "Preventiva em 48 horas. Kit de vedação já reservado para a próxima janela.", sector: "laboratorio" },
      { cat: "Chamados", title: "Chamados do Laboratório e tempo de resposta", url: "gottcured.com.br / chamados / laboratorio", desc: "18 chamados abertos. Maior concentração em vedação, calibração e reagente.", sector: "laboratorio" },
      { cat: "Agendamentos", title: "Exames do Laboratório e remanejamento", url: "gottcured.com.br / laboratorio / exames", desc: "Tempo médio de 42 minutos. Remanejamento da tarde feito com antecedência.", sector: "laboratorio" },
      { cat: "Finanças", title: "Finanças do Laboratório — receita, margem e prejuízo por exame", url: "gottcured.com.br / laboratorio / financas", desc: "Receita, custo e margem por exame, exames com prejuízo, exames enviados a laboratório de apoio, repetição, faturamento por convênio e valor agregado ao hospital.", sector: "laboratorio" },
    ];
    const scored = pool.map((r) => ({ ...r, score: ["clinica", "consulta", "agendamento", "laboratorio", "exame", "reagend", "chamados", "autoclave", "ultrassom"].filter((k) => q.includes(k) && (r.title + r.desc + r.cat).toLowerCase().includes(k)).length }));
    const matched = scored.filter((r) => r.score > 0 || q.length < 3 || (r.title + r.desc).toLowerCase().includes(q)).sort((a, b) => b.score - a.score);
    const base = matched.length ? matched : pool;
    return filter === "Todos" ? base : base.filter((r) => r.cat === filter);
  }, [view, filter]);

  const matchedPatients = useMemo(() => {
    if (view.kind !== "results") return [];
    const q = norm(view.query);
    if (q.includes("paciente")) return patients;
    return patients.filter(p => norm(p.name).includes(q) || (q.length >= 3 && norm(p.name).split(" ").some(w => w.startsWith(q))) || onlyDigits(p.cpf).includes(onlyDigits(view.query)) || norm(p.insurance).includes(q));
  }, [view, patients]);

  const predictiveActive = PREDICTIVE_ALERTS.filter((a) => !ignoredIds.has(a.id) && !resolvedIds.has(a.id));
  const predictiveVisible = predictiveActive.filter((a) => (alertKindFilter === "Todos" || (alertKindFilter === "Urgentes" && (a.level === "Alto" || a.probability >= 80)) || (alertKindFilter === "Críticos" && a.probability >= 85 && a.level === "Alto") || alertKindFilter === "Previsões") && (alertSearch.trim() === "" || (a.title + a.detail + a.reason + a.category).toLowerCase().includes(alertSearch.toLowerCase())));
  function goToClinicaTab(tab: string, patientId?: string) { if (patientId) setSelectedPatientId(patientId); setSectorTab(tab); setView({ kind: "sector", id: "clinica" }); setBellOpen(false); window.scrollTo({ top: 0 }); }
  async function markPredictiveDone(a: PredictiveAlert, msg: string) { if (await persistAlert(a.id, "done")) { setPredictiveDone(s => new Set(s).add(a.id)); setNotice(msg); } }
  function handlePredictiveAction(a: PredictiveAlert) {
    const choice = predictiveChoice[a.id] || a.actionOptions?.[0] || a.actionLabel;
    if (a.id === "p-ret-1") { setNotice("Retorno de pré-natal aberto em Acompanhamento e Continuidade — confirme a data com a paciente."); goToClinicaTab("Acompanhamento e Continuidade", a.patientId); return; }
    if (a.id === "p-ret-2") { setNotice("Solicitação de exame aberta em Prescrição e Solicitações — confirme Hemoglobina glicada."); goToClinicaTab("Prescrição e Solicitações", a.patientId); return; }
    if (a.id === "p-rec-1") { setNotice("Receita prevista aberta em Finanças da Clínica."); goToClinicaTab("Finanças da Clínica"); return; }
    if (a.id === "p-rec-2" || a.id === "p-cons-1" || a.id === "p-cons-2") { if (a.id.startsWith("p-cons")) { markPredictiveDone(a, `Compra solicitada: ${a.title}. Verifique o pedido em Controle de Insumos.`); goToClinicaTab("Controle de Insumos"); return; } setNotice("Custo previsto de insumos aberto em Controle de Insumos."); goToClinicaTab("Controle de Insumos"); return; }
    if (a.id === "p-var-1" && a.patientId) { setNotice(`Paciente aberto: ${a.title}.`); openPatient(a.patientId); return; }
    if (a.id === "p-var-2") { setNotice("Padrão de atendimento aberto em Equipe e Produtividade."); goToClinicaTab("Equipe e Produtividade"); return; }
    if (a.id === "p-eleg-1") { setNotice("Programas de Crônicos e Prevenção abertos em Acompanhamento e Continuidade — selecione o programa de Diabetes."); goToClinicaTab("Acompanhamento e Continuidade"); return; }
    if (a.id === "p-eleg-2") { markPredictiveDone(a, "Convite para Check-up anual registrado para Ana Beatriz Costa."); return; }
    markPredictiveDone(a, `Ação registrada: ${choice} — ${a.title}.`);
  }
  async function ignorePredictive(a: PredictiveAlert) { if (await persistAlert(a.id, "ignored")) setIgnoredIds(s => new Set(s).add(a.id)); }
  async function resolvePredictive(a: PredictiveAlert) { if (await persistAlert(a.id, "resolved")) setResolvedIds(s => new Set(s).add(a.id)); }
  const visibleAlerts = alertGroup === "previsoes" ? [] : alerts.filter((a) => (severity === "Todas" || a.severity === severity) && (sectorFilter === "Todos" || a.sector === sectorFilter) && (alertKindFilter === "Todos" || alertKindFilter === "Previsões" ? alertKindFilter === "Todos" : alertKindFilter === "Urgentes" ? (a.severity === "Alto" || a.severity === "Crítico") : (a.severity === "Crítico")) && (alertSearch.trim() === "" || (a.title + a.detail + a.equipment).toLowerCase().includes(alertSearch.toLowerCase())));

  const roi = useMemo(() => {
    const base = 228000; const gain = Math.round((preventiva - 60) * 2200 + (equipe - 7) * 9000 + (investimento - 80) * 320);
    return { economia: base + gain, disponibilidade: Math.min(99.2, 94.8 + preventiva * 0.025 + equipe * 0.12), custo: Math.max(760, 1280 - (preventiva - 60) * 4 - (investimento - 80) * 1.2) };
  }, [preventiva, equipe, investimento]);

  const sector = view.kind === "sector" ? SECTORS.find((s) => s.id === view.id) : undefined;
  const sectorSearch: { type: "all" } | { type: "single"; id: string } | null = view.kind === "results" ? (isAllSectorsQuery(view.query) ? { type: "all" } : (() => { const id = sectorIdForQuery(view.query); return id ? { type: "single", id } : null; })()) : null;
  const resultsAi = sectorSearch?.type === "single" ? pickSuggestions(SECTOR_DETAILS[sectorSearch.id].ai, aiCycle, 4) : pickSuggestions(GLOBAL_AI, aiCycle, 4);
  const singleAiTwo = sectorSearch?.type === "single" ? pickSuggestions(SECTOR_DETAILS[sectorSearch.id].ai, aiCycle, 2) : [];
  function handleAiSuggestion(s: AiSuggestion) { setNotice(`IA: ${s.title} — ${s.detail}`); goSector(s.sectorId); }
  const page = sector ? PAGE_DATA[sector.id] : null;
  const sectorTabs = sector ? (sector.id === "clinica" ? ["Visão geral", "Atendimento e Consulta", "Cadastro de Pacientes", "Prescrição e Solicitações", "Sugestões para o Gestor", "Relatórios e Visualização", "Controle de Insumos", "Acompanhamento e Continuidade", "Procedimentos e Estrutura", "Equipe e Produtividade", "Chamados", "Equipamentos", "Preventiva", "Disponibilidade", "Finanças da Clínica", "Financeiro", "Qualidade", "Agendamentos"] : ["Visão geral", "Modo IA", "Cadastro e Catálogo de Exames", "Pedido e Agendamento", "WhatsApp e Comunicação", "Pedidos e Exames", "Coleta e Amostras", "Análise e Resultados", "Entrega de Resultados", "Qualidade e Rastreabilidade", "Controle de Insumos e Reagentes", "Tempo e Produtividade", "Finanças do Laboratório", "Integração com Outros Módulos", "Segurança e Conformidade", "Relatórios e Visualização", "Chamados", "Equipamentos", "Preventiva", "Disponibilidade", "Financeiro", "Qualidade", "Exames"]) : [];
  const isLabQuery = view.kind === "results" && norm(view.query).includes("laboratorio");
  const summarySector = isLabQuery ? SECTORS[1] : SECTORS[0];

  if (!authReady) return <main className="grid min-h-screen place-items-center text-sm text-[var(--muted)]">Verificando sessão…</main>;
  if (!authSession) return <LoginScreen onAuthenticated={setAuthSession} />;

  return <div data-safe-area-inset-root data-theme={theme} style={{ boxSizing: "border-box", paddingTop: "var(--safe-area-inset-top)", minHeight: "100vh", color: "var(--ink)" }} className="mac-shell overflow-x-clip">
    {view.kind !== "home" && <Topbar theme={theme} onTheme={() => setTheme(theme === "dark" ? "light" : "dark")} query={query} setQuery={setQuery} onSearch={doSearch} onHome={goHome} unread={unread} onBell={() => setBellOpen((v) => !v)} onNotice={setNotice} historySaving={historySaving} onSaveProfile={saveProfile} onSearchQuery={doSearch} />}

    {view.kind === "home" && <main className="mx-auto flex min-h-[calc(100vh-var(--safe-area-inset-top))] w-full max-w-[1240px] flex-col px-4">
      <div className="flex items-center justify-between gap-2 pt-3"><span className="mac-traffic" aria-hidden="true"><i /><i /><i /></span><span className="flex items-center gap-2">
        <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")} className="grid h-10 w-10 place-items-center rounded-full border border-[var(--line)] bg-[var(--surface)]" aria-label={theme === "dark" ? "Usar tema claro" : "Usar tema escuro"}>{theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}</button>
        <button onClick={() => setBellOpen((v) => !v)} className="relative grid h-10 w-10 place-items-center rounded-full border border-[var(--line)] bg-[var(--surface)]" aria-label="Abrir alertas"><Bell size={19} />{unread > 0 && <span className="absolute -right-1 -top-1 grid h-5 min-w-5 place-items-center rounded-full bg-[#C83E3E] px-1 text-[11px] font-bold text-white">{unread}</span>}</button>
        <ProfileMenu onNotice={setNotice} historySaving={historySaving} onSaveProfile={saveProfile} onSearchQuery={doSearch} /><button onClick={signOut} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2 text-xs font-bold">Sair</button>
      </span></div>
      <div className="flex flex-1 flex-col items-center justify-center py-8">
        <img src={logoUrl} alt="GottCured" style={{ background: "transparent" }} className="logo-img w-[min(78vw,430px)] object-contain" />
        <form onSubmit={(e) => { e.preventDefault(); doSearch(homeQuery); }} className="mt-7 flex h-[56px] w-full max-w-[640px] items-center gap-2 rounded-2xl border border-[var(--line-soft)] bg-[var(--surface)] py-1 pl-5 pr-1.5 shadow-[var(--shadow)]">
          <Search size={20} className="shrink-0 text-[var(--muted)]" /><input value={homeQuery} onChange={(e) => setHomeQuery(e.target.value)} placeholder="Pesquise..." aria-label="Pesquise" className="w-full bg-transparent text-[17px] outline-none placeholder:text-[var(--muted-2)]" /><button className="h-11 shrink-0 rounded-xl bg-[var(--primary)] px-5 text-[15px] font-bold text-white">Buscar</button>
        </form>
      </div>
      <p className="pb-5 text-center text-[12px] text-[var(--muted-2)]">GottCured · Clínica e Laboratório · Dados fictícios para demonstração</p>
    </main>}

    {view.kind === "results" && <main className="mx-auto max-w-[900px] px-4 py-6 sm:px-5">
      {!(sectorSearch?.type === "single" && sectorSearch.id === "laboratorio") && <AiMode suggestions={resultsAi} alerts={alerts} onViewAlerts={() => setBellOpen(true)} onOpenSector={goSector} onNotice={setNotice} sectorId={sectorSearch?.type === "single" ? sectorSearch.id : undefined} />}
      <p className="mt-5 text-[13px] text-[var(--muted)]">{sectorSearch?.type === "all" ? "2 setores contratados" : sectorSearch?.type === "single" ? "1 setor encontrado" : `Cerca de ${results.length} resultados`} para <strong className="text-[var(--ink)]">“{view.query}”</strong></p>
      {!sectorSearch && <div className="mt-4 flex gap-2 overflow-x-auto pb-1 no-scrollbar">{["Todos", "Setores", "Equipamentos", "Chamados", "Agendamentos"].map((f) => <button key={f} onClick={() => setFilter(f)} className={`pill shrink-0 px-3.5 py-2 text-[13px] font-semibold ${filter === f ? "chip-active" : ""}`}>{f}</button>)}</div>}
      {sectorSearch && <div className="mt-4 space-y-3">{(sectorSearch.type === "all" ? [...SECTORS] : SECTORS.filter((s) => s.id === sectorSearch.id)).map((s) => <article key={s.id} className="card p-4 sm:p-5"><button onClick={() => goSector(s.id)} className="text-left"><p className="text-[12px] text-[var(--muted)]">gottcured.com.br / {s.id}</p><h3 className="mt-1 text-[18px] font-bold leading-snug text-[var(--primary)] hover:underline">{s.name} — {s.desc}</h3></button><div className="mt-3 flex flex-wrap gap-2">{s.kpis.map(([l, v]) => <span key={l} className="pill px-2.5 py-1 text-[12px] font-bold">{l}: {v}</span>)}</div><button onClick={() => goSector(s.id)} className="mt-3 text-[13px] font-bold text-[var(--primary)]">Abrir {s.name} →</button></article>)}</div>}
      {sectorSearch?.type === "single" && <div><h3 className="mt-6 text-[17px] font-extrabold">Métricas gerais do setor</h3><div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{SECTOR_DETAILS[sectorSearch.id].general.map((m) => <div key={m.label} className="card p-4"><p className="text-[12px] font-bold uppercase tracking-wide text-[var(--muted)]">{m.label}</p><p className="kpi-num mt-2">{m.value}</p><p className="mt-2 text-[13px] leading-5 text-[var(--muted)]">{m.note}</p></div>)}</div></div>}
      {!sectorSearch && <>
      <section className="card mt-5 overflow-hidden p-5 sm:p-6" aria-label="Resposta da IA"><div className="flex items-center gap-2"><span className="grid h-8 w-8 place-items-center rounded-full bg-[var(--primary)] text-white"><Activity size={17} /></span><div><h2 className="text-[16px] font-extrabold">IA</h2><p className="text-[12px] text-[var(--muted)]">Resumo operacional com base nos registros atuais</p></div></div>
        {isLabQuery ? <p className="mt-4 text-[16px] leading-7">Para <strong>“{view.query}”</strong>, o ponto mais sensível está no <strong>Laboratório</strong>: a Autoclave A-03 concentra o maior impacto em exames e disponibilidade. A recomendação é concluir a preventiva da autoclave, manter o remanejamento da tarde e revisar a verificação dos equipamentos com falha recorrente.</p> : <p className="mt-4 text-[16px] leading-7">Para <strong>“{view.query}”</strong>, o ponto mais sensível está na <strong>Clínica</strong>: o absenteísmo e a fila de espera concentram o maior impacto na agenda. A recomendação é reforçar a confirmação das consultas, priorizar a fila por horário marcado e antecipar a calibração do ultrassom.</p>}
        <div className="mt-4 grid gap-3 sm:grid-cols-3"><div className="soft p-3"><p className="text-xs text-[var(--muted)]">Previsão — próximos 7 dias</p><p className="mt-1 font-bold">{isLabQuery ? "Risco moderado de nova parada" : "Risco moderado de fila maior"}</p></div><div className="soft p-3"><p className="text-xs text-[var(--muted)]">Impacto estimado</p><p className="mt-1 font-bold">{isLabQuery ? "Até 18 exames afetados" : "Até 18 pessoas aguardando"}</p></div><div className="soft p-3"><p className="text-xs text-[var(--muted)]">Próxima ação</p><p className="mt-1 font-bold">{isLabQuery ? "Preventiva em 48 horas" : "Confirmação das consultas"}</p></div></div>
        <button onClick={() => goSector(summarySector.id)} className="mt-5 inline-flex items-center gap-1.5 rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir {summarySector.name} <ArrowUpRight size={16} /></button>
      </section>
      <div className="mt-5 space-y-3">{results.map((r, i) => <article key={i} className="card p-4 sm:p-5"><button onClick={() => goSector(r.sector)} className="text-left"><p className="text-[12px] text-[var(--muted)]">{r.url}</p><h3 className="mt-1 text-[18px] font-bold leading-snug text-[var(--primary)] hover:underline">{r.title}</h3><p className="mt-1.5 text-[14px] leading-6 text-[var(--muted)]">{r.desc}</p></button><div className="mt-3 flex items-center gap-2 text-[12px]"><span className="pill px-2.5 py-1 font-bold">{r.cat}</span><button onClick={() => goSector(r.sector)} className="font-bold text-[var(--primary)]">Abrir setor →</button></div></article>)}</div>
      </>}
      <div className="mt-8 border-t border-[var(--line)] pt-5"><p className="mb-3 text-sm font-bold">Acesso rápido</p><div className="flex flex-wrap gap-2">{SECTORS.map((s) => <button key={s.id} onClick={() => goSector(s.id)} className="pill px-3 py-2 text-[13px] font-semibold">{s.name}</button>)}</div></div>
    </main>}

    {view.kind === "sector" && <div role="status" className="mx-auto mt-3 w-full max-w-[1240px] px-4"><div className="rounded-xl border border-[var(--line)] bg-[var(--surface-2)] px-3 py-2 text-xs leading-5 text-[var(--muted)]">Integração ativa: pacientes, alertas, preferências e equipe. Os demais fluxos de Clínica e Laboratório ainda são demonstrativos e não persistem no servidor.</div></div>}
    {view.kind === "sector" && sector && page && <div className="mac-window"><main className="mac-content">
      <button onClick={goHome} className="mb-4 mt-4 inline-flex items-center gap-1.5 text-sm font-bold text-[var(--primary)]"><ArrowLeft size={16} /> Voltar para a página inicial</button>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between"><div><p className="text-[12px] font-bold uppercase tracking-[0.16em] text-[var(--muted)]">Página do setor</p><h1 className="h-display mt-1 font-extrabold">{sector.name}</h1><p className="mt-2 max-w-[680px] text-[15px] leading-6 text-[var(--muted)]">{sector.desc}. Dados atualizados hoje, com indicadores operacionais, equipamentos, chamados e impacto no atendimento.</p></div><div className="flex flex-wrap gap-2">{sector.id === "clinica" && <button onClick={() => setSectorTab("Cadastro de Pacientes")} className="inline-flex items-center gap-1.5 rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white"><Users size={16} /> Cadastro de Pacientes</button>}<button onClick={() => setBellOpen(true)} className="pill px-4 py-2.5 text-sm font-bold">Ver alertas · {unread}</button><button onClick={() => doSearch(sector.name)} className="rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white">Pesquisar neste setor</button></div></div>

      <div className="mt-5 flex gap-2 overflow-x-auto pb-1 no-scrollbar">{sectorTabs.map((t) => <button key={t} onClick={() => setSectorTab(t)} className={`pill shrink-0 px-3.5 py-2 text-[13px] font-semibold ${sectorTab === t ? "chip-active" : ""}`}>{t}</button>)}</div>

      {sectorTab === "Cadastro de Pacientes" && sector.id === "clinica" && <div className="mt-5"><Section title="Cadastro de Pacientes" sub="Cadastro completo, prevenção de duplicidade, prontuário, histórico, alertas clínicos, documentos, familiares e linha do tempo." icon={<Users size={19} />}><PatientsModule patients={patients} selectedId={selectedPatientId} onSelect={setSelectedPatientId} onAddPatient={addPatient} onUpdatePatient={updatePatient} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Atendimento e Consulta" && sector.id === "clinica" && <div className="mt-5"><Section title="Atendimento e Consulta" sub="Painel do médico: pacientes do dia, chamada, consulta com cronômetro, resumo pré-consulta, telemedicina, equipe multiprofissional, encaminhamento, atestados, ausência e intercorrência." icon={<Stethoscope size={19} />}><AtendimentoModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Sugestões para o Gestor" && sector.id === "clinica" && <div className="mt-5"><Section title="Sugestões para o Gestor e Apoio ao Profissional" sub="Painel diferencial da Clínica: resumo pré-consulta, exames por protocolo, alertas clínicos, busca ativa, agenda, gargalos, investimento, comparativo, simulador, resumo mensal e eficiência. Sugestões são apoio — a decisão é do médico / gestor." icon={<Sparkles size={19} />}><SugestoesGestorModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} onOpenPatient={openPatient} alerts={alerts} /></Section></div>}
      {sectorTab === "Prescrição e Solicitações" && sector.id === "clinica" && <div className="mt-5"><Section title="Prescrição e Solicitações" sub="Prescrição eletrônica com alertas de alergia, interação e duplicidade, receitas de controle, exames ao Laboratório, assinatura digital, envio por WhatsApp e acompanhamento." icon={<Pill size={19} />}><label className="block text-sm font-bold">Paciente<select value={selectedPatientId || patients[0]?.id || ""} onChange={(e) => setSelectedPatientId(e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none">{patients.map(p => <option key={p.id} value={p.id}>{p.name} · {p.insurance}</option>)}</select></label>{(() => { const p = patients.find(x => x.id === selectedPatientId) || patients[0]; return p ? <div className="mt-4"><PrescricaoModule patient={p} onUpdatePatient={updatePatient} onNotice={setNotice} onOpenPatient={openPatient} /></div> : <p className="mt-4 text-sm text-[var(--muted)]">Selecione um paciente.</p>; })()}</Section></div>}
      {sectorTab === "Cadastro e Catálogo de Exames" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Cadastro e Catálogo de Exames" sub="Catálogo por área, valores de referência, preparo, perfis e pacotes, preços por convênio, exames internos × enviados e laboratórios de apoio — só no Laboratório." icon={<FlaskConical size={19} />}><CatalogoExamesModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Pedido e Agendamento" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Pedido e Agendamento" sub="Registro de pedido, pedido digital, agendamento de coleta, verificação de convênio e elegibilidade, classificação de prioridade, remarcação e cancelamento — só no Laboratório." icon={<FlaskConical size={19} />}><PedidoAgendamentoModule patients={patients} onNotice={setNotice} /></Section></div>}
      {sectorTab === "WhatsApp e Comunicação" && sector.id === "laboratorio" && <div className="mt-5"><Section title="WhatsApp e Comunicação com o Paciente" sub="Conversa simulada, lembrete com preparo, confirmação de presença, fila de coleta, atualização de etapas, resultado, recoleta, orientações pós-coleta, pesquisa de satisfação, transferência para atendente humano e consentimento — só no Laboratório. Simulação: nada é enviado para fora do app." icon={<MessageSquare size={19} />}><WhatsAppLabModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Pedidos e Exames" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Pedidos e Exames — Laboratório" sub="Pedidos enviados pela Clínica: pendentes, coleta, análise, resultado e avaliação. Resultados críticos ficam em destaque." icon={<FlaskConical size={19} />}><LabOrdersModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Coleta e Amostras" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Coleta e Amostras" sub="Etiquetas com código de barras, registro de coleta, rastreabilidade, recebimento, amostras registradas, nova coleta, transporte para laboratório de apoio e descarte controlado — só no Laboratório." icon={<FlaskConical size={19} />}><ColetaAmostrasModule patients={patients} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Análise e Resultados" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Análise e Resultados" sub="Validação de resultados com confirmação dupla para críticos, comparação com anteriores, laudo padronizado com assinatura digital, histórico completo e resultados de internados na unidade e no leito — só no Laboratório." icon={<FlaskConical size={19} />}><AnaliseResultadosModule patients={patients} onNotice={setNotice} onCriticalAlert={(a) => { setAlerts((prev) => prev.some((x) => x.id === a.id) ? prev : [a, ...prev]); setNotice(`Alerta crítico enviado para Alertas da Clínica — ${a.title}.`); }} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Entrega de Resultados" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Entrega de Resultados" sub="Resultados prontos para entrega por canal, confirmação com data/hora e responsável, rastreabilidade de cada laudo e segunda via com selo, solicitante e motivo — só no Laboratório." icon={<FileText size={19} />}><EntregaResultadosModule patients={patients} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Qualidade e Rastreabilidade" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Controle de Qualidade e Rastreabilidade" sub="Rastreabilidade por lote, controle de lotes e reagentes, controles diários com bloqueio automático em falha e ações corretivas registradas no histórico do lote — só no Laboratório." icon={<ShieldCheck size={19} />}><ControleQualidadeModule onNotice={setNotice} /></Section></div>}
      {sectorTab === "Tempo e Produtividade" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Tempo e Produtividade" sub="Tempos e TAT, volume e exames por hora, produtividade por profissional e equipamento, carga de trabalho, repetidos e recoletas, e fila de pendentes em tempo real — só no Laboratório." icon={<Clock3 size={19} />}><TempoProdutividadeModule onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Finanças do Laboratório" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Finanças do Laboratório" sub="Receita, custo e margem por exame, exames com prejuízo, exames enviados a laboratório de apoio, custo de repetição, faturamento por convênio, receita perdida, receita prevista, ticket médio, orçamento, investimento e valor agregado ao hospital — só no Laboratório." icon={<DollarSign size={19} />}><FinancasLaboratorioModule onNotice={setNotice} /></Section></div>}
      {sectorTab === "Integração com Outros Módulos" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Integração com Outros Módulos" sub="Chamado de manutenção pelo laboratório, pedidos de internados e resultados no leito, impacto de atrasos na permanência, pedidos de consultas e retornos, custo de reagente no Financeiro e visão consolidada no Dashboard Executivo — só no Laboratório." icon={<Repeat size={19} />}><IntegracaoLabModule patients={patients} onNotice={setNotice} onGoTab={setSectorTab} /></Section></div>}
      {sectorTab === "Segurança e Conformidade" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Segurança e Conformidade" sub="Trilha de auditoria de pedidos, resultados, retificações e acessos, com antes/depois, e assinatura digital com validade jurídica dos laudos — só no Laboratório." icon={<ShieldCheck size={19} />}><SegurancaLabModule patients={patients} onNotice={setNotice} /></Section></div>}
      {sectorTab === "Relatórios e Visualização" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Relatórios e Visualização" sub="Dashboard setorial do Laboratório, filtros globais, tendência diária/mensal/anual, mapa de calor, relatórios prontos, exportação e relatório anual 2026 — só no Laboratório." icon={<TrendingUp size={19} />}><RelatoriosLabModule onNotice={setNotice} /></Section></div>}
      
      {sectorTab === "Visão geral" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Inteligência e Previsão" sub="Resumo das previsões do Laboratório — abra a seção completa para agir em cada previsão." icon={<Sparkles size={19} />}><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm leading-6">Volume previsto amanhã: <strong>312 exames (+18%)</strong> · Pico 2ª-feira 8h–10h (+42% coletas) · Ruptura prevista: Reagente Glicose em 6 dias · Risco de falha 78% — Analisador Bioquímica.</p><button onClick={() => setSectorTab("Inteligência e Previsão")} className="rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white">Abrir Inteligência e Previsão →</button></div></Section></div>}
      {sectorTab === "Controle de Insumos e Reagentes" && sector.id === "laboratorio" && <div className="mt-5"><Section title="Controle de Insumos e Reagentes" sub="Cadastro de reagentes, entrada e retirada por lote, vínculo com exame / equipamento / bancada / paciente, estoque em tempo real, validade e bloqueio, armazenamento, alertas, perdas, ponto de reposição, rastreabilidade e custo — só no Laboratório." icon={<FlaskConical size={19} />}><ControleInsumosLabModule patients={patients} onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Controle de Insumos" && sector.id === "clinica" && <div className="mt-5"><Section title="Controle de Insumos" sub="Retirada por código de barras, vínculo com paciente/consulta/procedimento, kits com baixa automática, estoque por sala e armário, validade e lote, estoque mínimo, perdas, consumo sem registro, custo e tendência — só na Clínica." icon={<Package size={19} />}><InsumosClinicaModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Acompanhamento e Continuidade" && sector.id === "clinica" && <div className="mt-5"><Section title="Acompanhamento e Continuidade do Cuidado" sub="Programas de crônicos, linhas de cuidado, retornos, busca ativa, metas e adesão, vacinação, prevenção, pós-alta, questionários e plano compartilhado — só na Clínica." icon={<HeartPulse size={19} />}><ContinuityModule patients={patients} onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Procedimentos e Estrutura" && sector.id === "clinica" && <div className="mt-5"><Section title="Procedimentos e Estrutura da Clínica" sub="Agenda de salas e equipamentos, registro de procedimentos, esterilização e rastreabilidade, limpeza, gestão de salas, equipamentos da Clínica, termos de consentimento e intercorrências — só na Clínica." icon={<BedDouble size={19} />}><ProcedimentosEstruturaModule patients={patients} onUpdatePatient={updatePatient} onNotice={setNotice} onOpenPatient={openPatient} /></Section></div>}
      {sectorTab === "Equipe e Produtividade" && sector.id === "clinica" && <div className="mt-5"><Section title="Equipe e Produtividade" sub="Cadastro de profissionais, escala semanal, produtividade, tempo médio de consulta, carga e ociosidade, metas, satisfação e repasse — só na Clínica." icon={<Users size={19} />}><EquipeProdutividadeModule onNotice={setNotice} /></Section></div>}
      {sectorTab === "Finanças da Clínica" && sector.id === "clinica" && <div className="mt-5"><Section title="Finanças da Clínica" sub="Receita, custo e margem, faturamento por convênio e glosas, pacotes e contas a receber, receita prevista e perdida, orçamento, patrimônio, ROI, valor agregado e custo de equipamento parado — só na Clínica." icon={<DollarSign size={19} />}><FinancasClinicaModule onNotice={setNotice} /></Section></div>}
      {sectorTab === "Relatórios e Visualização" && sector.id === "clinica" && <div className="mt-5"><Section title="Relatórios e Visualização" sub="Dashboard setorial da Clínica, filtros globais, tendência, mapa de calor, relatórios prontos, exportação e relatório anual 2026 — só na Clínica." icon={<TrendingUp size={19} />}><RelatoriosVisualizacaoModule patients={patients} onNotice={setNotice} /></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Chamados") && <div className="mt-5 space-y-5"><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{sector.kpis.map(([l, v]) => <Kpi key={l} label={l} value={v} note="Indicador do dia, com base nos registros do setor." icon={<Activity size={15} />} />)}</div>
        {sector.id === "laboratorio" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><FlaskConical size={19} /></span><div><h3 className="font-extrabold">Cadastro e Catálogo de Exames</h3><p className="text-sm text-[var(--muted)]">Catálogo por área, valores de referência, preparo, pacotes, preços por convênio e laboratórios de apoio.</p></div></div><button onClick={() => setSectorTab("Cadastro e Catálogo de Exames")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Catálogo de Exames</button></div>}
        {sector.id === "laboratorio" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><Clock3 size={19} /></span><div><h3 className="font-extrabold">Tempo e Produtividade</h3><p className="text-sm text-[var(--muted)]">Coleta em 8 min · 94,2% dentro do prazo · 180 exames na fila · recoletas em 2,4% (meta &lt; 3%).</p></div></div><button onClick={() => setSectorTab("Tempo e Produtividade")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Tempo e Produtividade</button></div>}
        {sector.id === "laboratorio" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><FlaskConical size={19} /></span><div><h3 className="font-extrabold">Controle de Insumos e Reagentes</h3><p className="text-sm text-[var(--muted)]">Estoque por lote, validade e bloqueio, alertas de mínimo / ruptura e rastreabilidade do lote até o paciente.</p></div></div><button onClick={() => setSectorTab("Controle de Insumos e Reagentes")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Insumos e Reagentes</button></div>}
        {sector.id === "laboratorio" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><DollarSign size={19} /></span><div><h3 className="font-extrabold">Finanças do Laboratório</h3><p className="text-sm text-[var(--muted)]">Receita, margem e prejuízo por exame, exames enviados, repetição, convênios, receita perdida e prevista, ticket médio, orçamento, investimento e valor agregado.</p></div></div><button onClick={() => setSectorTab("Finanças do Laboratório")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Finanças do Laboratório</button></div>}
        {sector.id === "clinica" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><Users size={19} /></span><div><h3 className="font-extrabold">Cadastro de Pacientes</h3><p className="text-sm text-[var(--muted)]">{patients.length} pacientes cadastrados · Prontuário, histórico e alertas clínicos.</p></div></div><button onClick={() => setSectorTab("Cadastro de Pacientes")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Cadastro de Pacientes</button></div>}
        {sector.id === "clinica" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><BedDouble size={19} /></span><div><h3 className="font-extrabold">Procedimentos e Estrutura da Clínica</h3><p className="text-sm text-[var(--muted)]">Agenda de salas, procedimentos, esterilização, limpeza, salas, equipamentos, termos e intercorrências.</p></div></div><button onClick={() => setSectorTab("Procedimentos e Estrutura")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Procedimentos e Estrutura</button></div>}
        {sector.id === "clinica" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><Users size={19} /></span><div><h3 className="font-extrabold">Equipe e Produtividade</h3><p className="text-sm text-[var(--muted)]">Profissionais, escala semanal, produtividade, tempo médio, carga, metas, satisfação e repasse.</p></div></div><button onClick={() => setSectorTab("Equipe e Produtividade")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Equipe e Produtividade</button></div>}
        {sector.id === "clinica" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><DollarSign size={19} /></span><div><h3 className="font-extrabold">Finanças da Clínica</h3><p className="text-sm text-[var(--muted)]">Receita, margem, glosas, pacotes, contas a receber, orçamento, ROI e equipamento parado.</p></div></div><button onClick={() => setSectorTab("Finanças da Clínica")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Finanças da Clínica</button></div>}
        {sector.id === "clinica" && sectorTab === "Visão geral" && <div className="card flex flex-wrap items-center justify-between gap-3 p-4"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary)]"><TrendingUp size={19} /></span><div><h3 className="font-extrabold">Relatórios e Visualização</h3><p className="text-sm text-[var(--muted)]">Dashboard setorial, filtros globais, tendência, mapa de calor, relatórios prontos, exportação e relatório anual 2026.</p></div></div><button onClick={() => setSectorTab("Relatórios e Visualização")} className="rounded-full bg-[var(--primary)] px-4 py-2 text-sm font-bold text-white">Abrir Relatórios e Visualização</button></div>}
        <Section title="Chamados — abertura, complexidade e tempo" sub="Acompanhamento por complexidade, tempo médio, SLA e reabertura." icon={<Wrench size={19} />}><div className="grid gap-4 lg:grid-cols-2"><ChartCard title={sector.id === "clinica" ? "Consultas e chamados da semana" : "Chamados x exames da semana"}><div className="h-[240px]"><ResponsiveContainer><BarChart data={page.chamadosSemana}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="d" tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={tipStyle} /><Bar dataKey="v" fill="#0F5F5C" radius={[7, 7, 0, 0]} /></BarChart></ResponsiveContainer></div></ChartCard><div className="grid grid-cols-2 gap-3"><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Tempo médio de atendimento</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "1,8 h" : "6,4 h"}</p></div><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Tempo médio de reparo</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "3,2 h" : "11,8 h"}</p></div><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Reabertos</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "2,1%" : "4,8%"}</p></div><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Complexidade alta</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "12%" : "31%"}</p></div></div></div><div className="mt-4 overflow-x-auto"><table className="w-full min-w-[560px] text-left text-sm"><thead><tr className="text-[var(--muted)]"><th className="py-2 pr-3">Chamado</th><th className="py-2 pr-3">Equipamento</th><th className="py-2 pr-3">Complexidade</th><th className="py-2 pr-3">SLA</th><th className="py-2">Status</th></tr></thead><tbody>{page.chamados.map((r: string[]) => <tr key={r[0] + r[1]} className="border-t border-[var(--line)]"><td className="py-3 pr-3 font-bold">{r[0]}</td><td className="py-3 pr-3">{r[1]}</td><td className="py-3 pr-3">{r[2]}</td><td className="py-3 pr-3">{r[3]}</td><td className="py-3">{r[4]}</td></tr>)}</tbody></table></div></Section>
      </div>}
      {(sectorTab === "Visão geral" || sectorTab === "Equipamentos") && <div className="mt-5"><Section title="Equipamentos" sub="Equipamentos em atenção e histórico de ocorrências." icon={<Wrench size={19} />}><div className="grid gap-4 lg:grid-cols-2"><ChartCard title="Causas"><div className="h-[220px]"><ResponsiveContainer><PieChart><Pie data={page.causas} dataKey="value" nameKey="name" innerRadius={52} outerRadius={88} paddingAngle={2}>{page.causas.map((_: any, i: number) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie><Tooltip contentStyle={tipStyle} /></PieChart></ResponsiveContainer></div><div className="mt-2 flex flex-wrap gap-2">{page.causas.map((c: any, i: number) => <span key={c.name} className="pill px-2.5 py-1 text-xs"><i className="mr-1 inline-block h-2 w-2 rounded-full" style={{ background: COLORS[i % COLORS.length] }} />{c.name} · {c.value}%</span>)}</div></ChartCard><div className="soft p-4"><h3 className="font-bold">Equipamentos em atenção</h3><ul className="mt-3 space-y-3 text-sm">{page.equipamentos.map(([n, d]: string[]) => <li key={n} className="flex justify-between gap-3 border-b border-[var(--line)] pb-3"><span className="font-bold">{n}</span><span className="text-right text-[var(--muted)]">{d}</span></li>)}</ul><p className="mt-3 text-sm text-[var(--muted)]">Reincidência sugere causa raiz não resolvida. Revisão do procedimento e da peça aplicada.</p></div></div></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Preventiva") && <div className="mt-5"><Section title="Preventiva" sub="Calendário, percentual no prazo, previsão de falha, intervalo ideal e peças em estoque." icon={<CalendarClock size={19} />}><div className="grid gap-4 lg:grid-cols-[1.2fr_.8fr]"><div><div className="grid grid-cols-2 gap-3"><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Preventivas no prazo</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "84%" : "72%"}</p></div><div className="soft p-4"><p className="text-xs text-[var(--muted)]">Previsão de falha · 30 dias</p><p className="mt-1 text-2xl font-extrabold">{sector.id === "clinica" ? "2 equip." : "6 equip."}</p></div></div><div className="mt-3 space-y-2">{page.preventiva.map(([d, t]: string[]) => <div key={t} className="soft flex items-center justify-between gap-3 p-3"><span className="font-bold">{t}</span><span className="shrink-0 text-sm text-[var(--muted)]">{d}</span></div>)}</div></div><div className="soft p-4"><h3 className="font-bold">Intervalo ideal e estoque</h3><ul className="mt-3 space-y-3 text-sm leading-6 text-[var(--muted)]">{sector.id === "clinica" ? <><li><strong className="text-[var(--ink)]">Ultrassom:</strong> intervalo de 90 dias, com verificação intermediária de sensor.</li><li><strong className="text-[var(--ink)]">Salas:</strong> 60 dias. Verificação de equipamentos a cada início de turno.</li><li><strong className="text-[var(--ink)]">Monitor:</strong> 45 dias. Teste de bateria incluído na checagem.</li></> : <><li><strong className="text-[var(--ink)]">Autoclave:</strong> intervalo de 45 dias, com verificação intermediária de vedação.</li><li><strong className="text-[var(--ink)]">Centrífuga:</strong> 60 dias. Verificação de balanceamento a cada janela.</li><li><strong className="text-[var(--ink)]">Analisador:</strong> 30 dias. Reagente com cobertura controlada.</li></>}</ul><p className="mt-3 rounded-xl bg-[var(--primary-soft)] p-3 text-sm font-semibold">Peças críticas com cobertura média de 18 dias.</p></div></div></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Disponibilidade") && <div className="mt-5"><Section title="Disponibilidade e produtividade" sub="Disponibilidade, tempo parado, backup e produtividade do setor." icon={<Activity size={19} />}><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Kpi label="Disponibilidade" value={sector.id === "clinica" ? "98,1%" : "95,4%"} note="Meta: 97%. Desvio concentrado nos equipamentos em atenção." icon={<Activity size={15} />} /><Kpi label="Tempo parado" value={sector.id === "clinica" ? "18 h" : "142 h"} note="No mês · parte ligada a espera de verificação." icon={<Clock3 size={15} />} /><Kpi label="Backup disponível" value={sector.id === "clinica" ? "4 / 4" : "9 / 11"} note="Equipamentos de reserva prontos para uso." icon={<ShieldCheck size={15} />} /><Kpi label="Carga por turno" value={sector.id === "clinica" ? "312" : "1.284"} note={sector.id === "clinica" ? "Consultas por dia." : "Exames por dia."} icon={<Wrench size={15} />} /></div><div className="mt-4 overflow-x-auto"><table className="w-full min-w-[520px] text-left text-sm"><thead><tr className="text-[var(--muted)]"><th className="py-2">Turno</th><th className="py-2">Atendimentos</th><th className="py-2">Disponibilidade</th><th className="py-2">Foco</th></tr></thead><tbody>{(sector.id === "clinica" ? [["Manhã", "142", "98,4%", "Consultas"], ["Tarde", "128", "97,8%", "Consultas"], ["Noite", "42", "98,1%", "Retorno"]] : [["Manhã", "512", "96,1%", "Exames"], ["Tarde", "486", "95,8%", "Exames"], ["Noite", "286", "95,4%", "Exames"]]).map((r: string[]) => <tr key={r[0]} className="border-t border-[var(--line)]"><td className="py-3 font-bold">{r[0]}</td><td className="py-3">{r[1]}</td><td className="py-3">{r[2]}</td><td className="py-3">{r[3]}</td></tr>)}</tbody></table></div></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Financeiro") && <div className="mt-5"><Section title="Financeiro básico" sub="Custo por chamado, custo do mês, economia e previsão do setor." icon={<DollarSign size={19} />}><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Kpi label="Custo por chamado" value={page.financeiro.custoChamado} note="Média do trimestre, com peças e mão de obra." icon={<DollarSign size={15} />} /><Kpi label="Custo do mês" value={page.financeiro.custoMes} note="Custo total do setor no mês." icon={<Clock3 size={15} />} /><Kpi label="Economia interna" value={page.financeiro.economia} note="Economia com reparos e revisão de fluxo." icon={<TrendingUp size={15} />} /><Kpi label="Retorno" value={page.financeiro.roi} note="Economia comparada ao custo de terceirização." icon={<TrendingUp size={15} />} /></div><div className="mt-4 grid gap-4 lg:grid-cols-2"><ChartCard title="Previsão de gastos"><div className="h-[220px]"><ResponsiveContainer><AreaChart data={[{ m: "Jul", v: 128 }, { m: "Ago", v: 142 }, { m: "Set", v: 135 }, { m: "Out", v: 152 }, { m: "Nov", v: 148 }, { m: "Dez", v: 164 }]}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="m" tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={tipStyle} formatter={(v: any) => [`R$ ${v} mil`, "Previsão"]} /><Area type="monotone" dataKey="v" stroke="#0F5F5C" fill="#0F5F5C" fillOpacity={0.16} strokeWidth={2.5} /></AreaChart></ResponsiveContainer></div></ChartCard><div className="soft p-4"><h3 className="font-bold">Decisão do setor</h3><p className="mt-2 text-sm leading-6 text-[var(--muted)]">{sector.id === "clinica" ? "Priorizar a confirmação das consultas e a calibração do ultrassom. Manter a fila organizada por horário marcado." : "Priorizar a preventiva da autoclave e o remanejamento dos exames. Manter o kit de vedação reservado."}</p><div className="mt-3 space-y-2 text-sm"><p className="flex justify-between"><span>Preventivas no prazo</span><strong>{sector.id === "clinica" ? "84%" : "72%"}</strong></p><p className="flex justify-between"><span>SLA no prazo</span><strong>{sector.id === "clinica" ? "95%" : "89%"}</strong></p></div><p className="mt-3 rounded-xl bg-[var(--primary-soft)] p-3 text-sm font-semibold">Recomendação: agir na janela atual evita parada e remanejamento maior na semana.</p></div></div></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Qualidade") && <div className="mt-5"><Section title="Qualidade" sub="Indicadores de qualidade e satisfação do setor." icon={<ShieldCheck size={19} />}><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{page.qualidade.map(([l, v, n]: string[]) => <Kpi key={l} label={l} value={v} note={n} icon={<ShieldCheck size={15} />} />)}</div></Section></div>}
      {(sectorTab === "Visão geral" || sectorTab === "Agendamentos" || sectorTab === "Exames") && <div className="mt-5"><Section title={sector.id === "clinica" ? "Agendamentos" : "Exames"} sub={sector.id === "clinica" ? "Consultas, agendamentos, fila e satisfação." : "Exames, paradas, reagendados e tempo médio."} icon={<CalendarClock size={19} />}><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{page.agenda.map(([l, v, n]: string[]) => <Kpi key={l} label={l} value={v} note={n} icon={<CalendarClock size={15} />} />)}</div><div className="mt-4 soft p-4"><h3 className="font-bold">Simulação de cenários</h3><p className="text-sm text-[var(--muted)]">Ajuste as alavancas para estimar economia, disponibilidade e custo por chamado.</p>{[["Preventivas no prazo", preventiva, setPreventiva, "%", 40, 95], ["Equipe em campo", equipe, setEquipe, "", 5, 14], ["Investimento mensal", investimento, setInvestimento, " mil", 60, 220]].map(([label, val, setter, suffix, min, max]: any) => <label key={label} className="mt-4 block"><span className="flex justify-between text-sm font-bold"><span>{label}</span><span>{val}{suffix}</span></span><input type="range" min={min} max={max} value={val} onChange={(e) => setter(Number(e.target.value))} className="mt-2 w-full accent-[#0F5F5C]" /></label>)}<div className="mt-4 grid grid-cols-3 gap-2 text-center"><div className="rounded-xl bg-[var(--surface)] p-3"><p className="text-[11px] text-[var(--muted)]">Economia</p><p className="font-extrabold">{money(roi.economia)}</p></div><div className="rounded-xl bg-[var(--surface)] p-3"><p className="text-[11px] text-[var(--muted)]">Disponibilidade</p><p className="font-extrabold">{roi.disponibilidade.toFixed(1)}%</p></div><div className="rounded-xl bg-[var(--surface)] p-3"><p className="text-[11px] text-[var(--muted)]">Custo / chamado</p><p className="font-extrabold">{money(roi.custo)}</p></div></div></div></Section></div>}
      <p className="mt-8 pb-4 text-center text-xs text-[var(--muted-2)]">GottCured · Clínica e Laboratório · Dados fictícios para demonstração</p>
    </main></div>}

    {bellOpen && <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/35 p-3 pt-[calc(var(--safe-area-inset-top)+12px)]" onClick={() => setBellOpen(false)}><div className="card max-h-[86vh] w-full max-w-[680px] overflow-hidden shadow-[var(--shadow)]" onClick={(e) => e.stopPropagation()}><div className="flex items-start justify-between gap-3 border-b border-[var(--line)] p-4"><div><h2 className="text-xl font-extrabold">Alertas</h2><p className="mt-1 text-sm text-[var(--muted)]">{unread} não lidos · {alerts.length + predictiveActive.length} no total · {predictiveActive.length} previsões da IA</p></div><div className="flex gap-2"><button disabled={saving} onClick={markAll} className="pill px-3 py-2 text-[13px] font-bold disabled:opacity-50">{saving ? "Salvando…" : "Marcar todos como lidos"}</button><button onClick={() => setBellOpen(false)} className="grid h-9 w-9 place-items-center rounded-full border border-[var(--line)]" aria-label="Fechar alertas"><X size={18} /></button></div></div><div className="grid gap-2 border-b border-[var(--line)] p-4 sm:grid-cols-3"><input value={alertSearch} onChange={(e) => setAlertSearch(e.target.value)} placeholder="Buscar alerta…" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2 text-sm outline-none" /><select value={severity} onChange={(e) => setSeverity(e.target.value)} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2 text-sm"><option>Todas</option><option>Crítico</option><option>Alto</option><option>Médio</option></select><select value={sectorFilter} onChange={(e) => setSectorFilter(e.target.value)} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2 text-sm"><option>Todos</option>{Array.from(new Set(alerts.map((a) => a.sector))).map((s) => <option key={s}>{s}</option>)}</select></div><div className="border-b border-[var(--line)] px-4 pb-3 pt-1"><div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar" role="tablist" aria-label="Grupos de alertas"><button onClick={() => setAlertGroup("todos")} className={`pill shrink-0 px-3.5 py-2 text-[13px] font-semibold ${alertGroup === "todos" ? "chip-active" : ""}`}>Todos</button><button onClick={() => setAlertGroup("previsoes")} className={`pill shrink-0 px-3.5 py-2 text-[13px] font-semibold ${alertGroup === "previsoes" ? "chip-active" : ""}`}>Previsões da IA · {predictiveActive.length}</button></div><div className="mt-1 flex gap-2 overflow-x-auto pb-1 no-scrollbar" aria-label="Filtros de alertas">{["Todos", "Urgentes", "Previsões", "Críticos"].map((f) => <button key={f} onClick={() => setAlertKindFilter(f)} className={`pill shrink-0 px-3 py-1.5 text-[12px] font-semibold ${alertKindFilter === f ? "chip-active" : ""}`}>{f}</button>)}</div>{alertGroup === "previsoes" && <p className="mt-1 text-[13px] text-[var(--muted)]">Previsões da IA — Clínica · cada previsão mostra probabilidade, motivo e ação sugerida.</p>}<div className={`mt-2 space-y-2 overflow-y-auto pr-0.5 ${alertGroup === "previsoes" ? "max-h-[46vh]" : "max-h-[26vh]"}`}>{predictiveVisible.map((a) => <article key={a.id} className="rounded-2xl border border-[var(--line)] bg-[var(--surface-3)] p-3"><div className="flex flex-wrap items-center justify-between gap-2"><span className="rounded-full bg-[var(--primary-soft)] px-2.5 py-1 text-[11px] font-bold text-[var(--primary)]">{a.category}</span><span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${a.level === "Alto" ? "bg-[#F8DEDC] text-[#8B2626]" : a.level === "Médio" ? "bg-[#FFF0C5] text-[#7A5600]" : "bg-[var(--primary-soft)] text-[var(--primary)]"}`}>Nível {a.level} · {a.probability}%</span></div><h3 className="mt-2 text-[14px] font-extrabold leading-snug">{a.title}</h3><p className="mt-1 text-[13px] leading-5 text-[var(--muted)]">{a.detail}</p><p className="mt-1 text-[13px] leading-5"><strong>Motivo:</strong> {a.reason}</p><div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--surface-2)]"><div className="h-full rounded-full bg-[var(--primary)]" style={{ width: `${a.probability}%` }} /></div>{predictiveDone.has(a.id) && <p className="mt-2 text-[12px] font-bold text-[var(--ok)]">✓ Ação feita</p>}{a.actionOptions && <label className="mt-2 block text-[12px] font-bold">Ação sugerida<select value={predictiveChoice[a.id] || a.actionOptions[0]} onChange={(e) => setPredictiveChoice((p) => ({ ...p, [a.id]: e.target.value }))} className="mt-1 w-full rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2 text-[13px]">{a.actionOptions.map((o) => <option key={o}>{o}</option>)}</select></label>}<div className="mt-2 flex flex-wrap gap-2"><button onClick={() => handlePredictiveAction(a)} className="rounded-full bg-[var(--primary)] px-3 py-1.5 text-[12px] font-bold text-white">{a.actionLabel}</button><button onClick={() => ignorePredictive(a)} className="pill px-3 py-1.5 text-[12px] font-bold">Ignorar</button><button onClick={() => resolvePredictive(a)} className="pill px-3 py-1.5 text-[12px] font-bold">Marcar como resolvido</button></div></article>)}{predictiveVisible.length === 0 && <p className="p-2 text-sm text-[var(--muted)]">Nenhuma previsão com esses filtros.</p>}</div></div><div className={`overflow-y-auto p-3 ${alertGroup === "todos" ? "max-h-[28vh]" : "max-h-[52vh]"}`}>{visibleAlerts.map((a) => <article key={a.id} className="mb-2 rounded-2xl border border-[var(--line)] p-4"><div className="flex flex-wrap items-center justify-between gap-2"><span className={`rounded-full px-2.5 py-1 text-xs font-bold ${a.severity === "Crítico" ? "bg-[#F8DEDC] text-[#8B2626]" : a.severity === "Alto" ? "bg-[#FFF0C5] text-[#7A5600]" : "bg-[var(--primary-soft)] text-[var(--primary)]"}`}>{a.severity}</span><span className="text-xs text-[var(--muted)]">{a.sector} · {a.time} · {readIds.has(a.id) ? "Lido" : snoozed.has(a.id) ? "Adiado" : "Não lido"}</span></div><h3 className="mt-2 font-extrabold">{a.title}</h3><p className="mt-1 text-sm leading-6 text-[var(--muted)]">{a.detail}</p><p className="mt-1 text-xs font-bold">{a.equipment}</p><div className="mt-3 flex flex-wrap gap-2">{[["Ver equipamento", () => { setBellOpen(false); goSector(a.sector === "Laboratório" ? "laboratorio" : "clinica"); }], ["Abrir chamado", () => setNotice(`Chamado criado para ${a.equipment}. A equipe foi notificada.`)], ["Adiar", () => snooze(a.id)], ["Marcar como lido", () => markRead(a.id)]].map(([label, fn]: any) => <button key={label} onClick={fn} className="pill px-3 py-1.5 text-[12px] font-bold">{label}</button>)}</div></article>)}{visibleAlerts.length === 0 && alertGroup !== "previsoes" && <p className="p-4 text-center text-sm text-[var(--muted)]">Nenhum alerta com esses filtros.</p>}</div></div></div>}
    {toast && <div className="fixed bottom-4 left-1/2 z-[60] w-[calc(100%-2rem)] max-w-[560px] -translate-x-1/2 rounded-2xl bg-[var(--ink)] px-4 py-3 text-sm font-semibold text-[var(--bg)] shadow-xl">{toast}</div>}
    {notice && <div className="fixed bottom-4 left-1/2 z-[60] flex w-[calc(100%-2rem)] max-w-[620px] -translate-x-1/2 items-center justify-between gap-3 rounded-2xl bg-[var(--surface)] px-4 py-3 text-sm font-semibold shadow-xl ring-1 ring-[var(--line)]"><span>{notice}</span><button onClick={() => setNotice("")} className="shrink-0 rounded-full px-2 py-1 text-[var(--primary)]">Fechar</button></div>}
  </div>;
}
