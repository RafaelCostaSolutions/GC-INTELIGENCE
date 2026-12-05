// Setor Clínica › Cadastro de Pacientes
import { useState } from "react";
import { ArrowLeft, AlertOctagon, AlertTriangle, Pill, CheckCircle2, FileText, Phone, UserPlus } from "lucide-react";
import { onlyDigits } from "../../../data/clinica";
import { norm } from "../../../data/comum";
import { type Patient } from "../../../types/clinica";
import { PrescricaoModule } from "../prescricao/index";
import { ProntuarioModule } from "./ProntuarioModule";
import { COMPLEXITY_STYLE, EMPTY_FORM } from "./dados";
import { findDuplicatePatient } from "./utils";

export function PatientsModule({ patients, selectedId, onSelect, onAddPatient, onUpdatePatient, onNotice }: { patients: Patient[]; selectedId: string | null; onSelect: (id: string | null) => void; onAddPatient: (p: Patient) => Promise<Patient>; onUpdatePatient: (p: Patient) => Promise<void>; onNotice: (m: string) => void }) {
  const [search, setSearch] = useState("");
  const [complexity, setComplexity] = useState("Todas");
  const [profileFilter, setProfileFilter] = useState("Todos");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [allowDuplicate, setAllowDuplicate] = useState(false);
  const [savingPatient, setSavingPatient] = useState(false);
  const [detailTab, setDetailTab] = useState("Dados");
  const [fam, setFam] = useState({ name: "", relation: "", phone: "" });
  const [doc, setDoc] = useState({ name: "", type: "Exame externo" });
  const selected = patients.find(p => p.id === selectedId) || null;
  const duplicate = showForm ? findDuplicatePatient(patients, form.name, form.cpf, form.birth) : null;
  const filtered = patients.filter(p => {
    const q = norm(search);
    const okSearch = !q || norm(p.name).includes(q) || onlyDigits(p.cpf).includes(onlyDigits(search)) || norm(p.insurance).includes(q) || norm(p.profile).includes(q);
    return okSearch && (complexity === "Todas" || p.complexity === complexity) && (profileFilter === "Todos" || p.profile === profileFilter);
  });
  const profiles = ["Todos", ...Array.from(new Set(patients.map(p => p.profile)))];
  function setF<K extends keyof typeof EMPTY_FORM>(k: K, v: string) { setForm(prev => ({ ...prev, [k]: v })); if (errors[k]) setErrors(prev => ({ ...prev, [k]: "" })); if (k === "cpf" || k === "name" || k === "birth") setAllowDuplicate(false); }
  async function submit() {
    const errs: Record<string, string> = {};
    if (!form.name.trim()) errs.name = "Nome completo é obrigatório.";
    if (!form.cpf.trim()) errs.cpf = "CPF é obrigatório.";
    else if (onlyDigits(form.cpf).length !== 11) errs.cpf = "Informe um CPF com 11 dígitos.";
    if (!form.birth) errs.birth = "Data de nascimento é obrigatória.";
    if (!form.sex) errs.sex = "Sexo é obrigatório.";
    if (!form.phone.trim()) errs.phone = "Telefone é obrigatório.";
    if (!form.insurance) errs.insurance = "Convênio é obrigatório.";
    setErrors(errs);
    if (Object.values(errs).some(Boolean)) { onNotice("Confira os campos obrigatórios do cadastro."); return; }
    const dup = findDuplicatePatient(patients, form.name, form.cpf, form.birth);
    if (dup && !allowDuplicate) { onNotice("Possível duplicidade: paciente já cadastrado. Abra o cadastro existente ou escolha continuar mesmo assim."); return; }
    setSavingPatient(true);
    const newPatient: Patient = { id: `p-${Date.now()}`, name: form.name.trim(), cpf: form.cpf.trim(), birth: form.birth, sex: form.sex, phone: form.phone.trim(), email: form.email.trim(), address: form.address.trim(), insurance: form.insurance, card: form.card.trim() || "—", guardianName: form.guardianName.trim(), guardianRelation: form.guardianRelation.trim(), guardianPhone: form.guardianPhone.trim(), notes: form.notes.trim(), profile: "Adulto", complexity: "Baixa", allergies: [], comorbidities: [], meds: [], history: [{ date: new Date().toLocaleDateString("pt-BR"), type: "Cadastro", professional: "Recepção — Clínica", result: "Cadastro criado", detail: "Paciente cadastrado na Clínica." }], documents: [], family: form.guardianName ? [{ name: form.guardianName, relation: form.guardianRelation || "Responsável legal", phone: form.guardianPhone, emergency: true }] : [], timeline: [{ date: new Date().toLocaleDateString("pt-BR"), type: "Cadastro", title: "Cadastro criado", detail: "Paciente cadastrado na Clínica." }] };
    try {
      const saved = await onAddPatient(newPatient);
      setForm(EMPTY_FORM); setShowForm(false); setAllowDuplicate(false); onSelect(saved.id); setDetailTab("Dados");
    } catch {
      // The parent displays the server error; keep the form available for correction/retry.
    } finally {
      setSavingPatient(false);
    }
  }
  async function addFamily() {
    if (!selected) return;
    if (!fam.name.trim() || !fam.phone.trim()) { onNotice("Informe nome e telefone do contato."); return; }
    await onUpdatePatient({ ...selected, family: [...selected.family, { name: fam.name.trim(), relation: fam.relation.trim() || "Contato", phone: fam.phone.trim(), emergency: true }] });
    setFam({ name: "", relation: "", phone: "" }); onNotice("Contato de emergência adicionado.");
  }
  async function addDoc() {
    if (!selected) return;
    if (!doc.name.trim()) { onNotice("Informe o nome do documento."); return; }
    await onUpdatePatient({ ...selected, documents: [...selected.documents, { name: doc.name.trim(), type: doc.type, date: new Date().toLocaleDateString("pt-BR"), size: "—" }] });
    setDoc({ name: "", type: "Exame externo" }); onNotice("Documento registrado na lista do paciente.");
  }
  if (selected) {
    return <div>
      <button onClick={() => onSelect(null)} className="inline-flex items-center gap-1.5 text-sm font-bold text-[var(--primary)]"><ArrowLeft size={16} /> Voltar para a lista de pacientes</button>
      <div className="card mt-4 p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><p className="text-[12px] font-bold uppercase tracking-wide text-[var(--muted)]">Prontuário · Clínica</p><h2 className="mt-1 text-[22px] font-extrabold leading-tight">{selected.name}</h2><p className="mt-1 text-sm text-[var(--muted)]">CPF {selected.cpf} · Nasc. {selected.birth.split("-").reverse().join("/")} · {selected.insurance}{selected.card !== "—" ? ` · ${selected.card}` : ""}</p></div>
          <div className="flex flex-wrap gap-2"><span className={`rounded-full px-3 py-1.5 text-[12px] font-bold ${COMPLEXITY_STYLE[selected.complexity]}`}>{selected.complexity}</span><span className="rounded-full bg-[var(--primary-soft)] px-3 py-1.5 text-[12px] font-bold text-[var(--primary)]">{selected.profile}</span></div>
        </div>
        {/* ALERTAS CLÍNICOS EM DESTAQUE */}
        <div className="mt-4 space-y-2" aria-label="Alertas clínicos">
          {selected.allergies.map(a => <div key={a} className="flex items-center gap-2 rounded-xl bg-[#F8DEDC] px-3 py-2.5 text-sm font-extrabold text-[#8B2626]"><AlertOctagon size={18} className="shrink-0" /> ALERGIA: {a} — verificar antes de prescrever ou aplicar medicação.</div>)}
          {selected.comorbidities.map(c => <div key={c} className="flex items-center gap-2 rounded-xl bg-[#FFF0C5] px-3 py-2.5 text-sm font-bold text-[#7A5600]"><AlertTriangle size={18} className="shrink-0" /> {c} — comorbidade em acompanhamento.</div>)}
          {selected.meds.map(m => <div key={m} className="flex items-center gap-2 rounded-xl bg-[var(--primary-soft)] px-3 py-2.5 text-sm font-bold text-[var(--primary)]"><Pill size={18} className="shrink-0" /> Uso contínuo: {m}</div>)}
          {!selected.allergies.length && !selected.comorbidities.length && !selected.meds.length && <div className="flex items-center gap-2 rounded-xl bg-[var(--surface-3)] px-3 py-2.5 text-sm text-[var(--muted)]"><CheckCircle2 size={18} /> Sem alergias, comorbidades ou medicamentos de uso contínuo registrados.</div>}
        </div>
        <div className="mt-4 flex gap-2 overflow-x-auto pb-1 no-scrollbar">{["Dados", "Prontuário Eletrônico", "Prescrição e Solicitações", "Histórico", "Documentos", "Familiares", "Linha do tempo"].map(t => <button key={t} onClick={() => setDetailTab(t)} className={`pill shrink-0 px-3.5 py-2 text-[13px] font-semibold ${detailTab === t ? "chip-active" : ""}`}>{t}</button>)}</div>
        {detailTab === "Prescrição e Solicitações" && <div className="mt-4"><div className="soft p-4 sm:p-5"><h3 className="text-[17px] font-extrabold">Prescrição e Solicitações</h3><p className="mt-1 text-sm text-[var(--muted)]">Prescrição eletrônica com alertas, receitas de controle, exames ao Laboratório, assinatura digital, envio por WhatsApp e acompanhamento.</p><div className="mt-4"><PrescricaoModule patient={selected} onUpdatePatient={onUpdatePatient} onNotice={onNotice} onOpenPatient={(id) => onSelect(id)} /></div></div></div>}
        {detailTab === "Prontuário Eletrônico" && <div className="mt-4"><div className="soft p-4 sm:p-5"><h3 className="text-[17px] font-extrabold">Prontuário Eletrônico</h3><p className="mt-1 text-sm text-[var(--muted)]">Consulta e evolução, sinais vitais com gráficos, diagnósticos CID, anexos, procedimentos e plano de cuidado — tudo salvo no cadastro deste paciente.</p><div className="mt-4"><ProntuarioModule patient={selected} onUpdatePatient={onUpdatePatient} onNotice={onNotice} /></div></div></div>}
        {detailTab === "Dados" && <div className="mt-4 grid gap-3 sm:grid-cols-2"><div className="soft p-4"><h3 className="font-bold">Dados pessoais</h3><dl className="mt-3 space-y-2 text-sm"><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">Nome</dt><dd className="text-right font-bold">{selected.name}</dd></div><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">CPF</dt><dd className="text-right font-bold">{selected.cpf}</dd></div><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">Nascimento</dt><dd className="text-right font-bold">{selected.birth.split("-").reverse().join("/")}</dd></div><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">Sexo</dt><dd className="text-right font-bold">{selected.sex}</dd></div></dl></div><div className="soft p-4"><h3 className="font-bold">Contato e endereço</h3><dl className="mt-3 space-y-2 text-sm"><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">Telefone</dt><dd className="text-right font-bold">{selected.phone}</dd></div><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">E-mail</dt><dd className="text-right font-bold break-all">{selected.email || "—"}</dd></div><div className="flex justify-between gap-3"><dt className="text-[var(--muted)]">Endereço</dt><dd className="text-right font-bold">{selected.address || "—"}</dd></div></dl></div><div className="soft p-4"><h3 className="font-bold">Convênio</h3><p className="mt-2 text-sm"><strong>{selected.insurance}</strong> · {selected.card}</p></div><div className="soft p-4"><h3 className="font-bold">Responsável legal</h3><p className="mt-2 text-sm">{selected.guardianName || "—"} · {selected.guardianRelation || "—"} · {selected.guardianPhone || "—"}</p>{selected.notes && <p className="mt-2 text-sm text-[var(--muted)]">Observações: {selected.notes}</p>}</div><div className="soft p-4 sm:col-span-2"><h3 className="font-bold">Classificação</h3><p className="mt-2 text-sm">Perfil: <strong>{selected.profile}</strong> · Nível de complexidade: <strong>{selected.complexity}</strong></p><p className="mt-1 text-sm text-[var(--muted)]">A classificação orienta a prioridade de atendimento e o acompanhamento da equipe da Clínica.</p></div></div>}
        {detailTab === "Histórico" && <div className="mt-4 space-y-3">{selected.history.map((h, i) => <article key={i} className="soft p-4"><div className="flex flex-wrap justify-between gap-2"><span className="pill px-2.5 py-1 text-xs font-bold">{h.type}</span><span className="text-xs text-[var(--muted)]">{h.date}</span></div><h3 className="mt-2 font-bold">{h.professional}</h3><p className="mt-1 text-sm"><strong>Resultado:</strong> {h.result}</p><p className="mt-1 text-sm text-[var(--muted)]">{h.detail}</p></article>)}{!selected.history.length && <p className="text-sm text-[var(--muted)]">Nenhum registro no histórico.</p>}</div>}
        {detailTab === "Documentos" && <div className="mt-4"><div className="grid gap-2 sm:grid-cols-[1fr_180px_auto]"><input value={doc.name} onChange={e => setDoc({ ...doc, name: e.target.value })} placeholder="Nome do documento — ex.: Receita — Losartana" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" aria-label="Nome do documento" /><select value={doc.type} onChange={e => setDoc({ ...doc, type: e.target.value })} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm"><option>Exame externo</option><option>Receita</option><option>Termo</option><option>Relatório</option></select><button onClick={addDoc} className="rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white">Adicionar documento</button></div><p className="mt-2 text-xs text-[var(--muted)]">Registre apenas o nome e o tipo do documento. O envio de arquivos ainda não está disponível.</p><div className="mt-4 space-y-2">{selected.documents.map((d, i) => <div key={i} className="soft flex flex-wrap items-center justify-between gap-3 p-3"><div className="flex items-center gap-2 min-w-0"><FileText size={18} className="shrink-0 text-[var(--primary)]" /><div className="min-w-0"><p className="truncate font-bold text-sm">{d.name}</p><p className="text-xs text-[var(--muted)]">{d.type} · {d.date} · {d.size}</p></div></div><button onClick={() => onNotice(`Visualização simulada: ${d.name}. O arquivo original fica arquivado no prontuário.`)} className="pill px-3 py-1.5 text-xs font-bold">Visualizar / Baixar</button></div>)}{!selected.documents.length && <p className="text-sm text-[var(--muted)]">Nenhum documento anexado.</p>}</div></div>}
        {detailTab === "Familiares" && <div className="mt-4"><div className="grid gap-2 sm:grid-cols-[1fr_180px_1fr_auto]"><input value={fam.name} onChange={e => setFam({ ...fam, name: e.target.value })} placeholder="Nome do contato" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" aria-label="Nome do contato" /><input value={fam.relation} onChange={e => setFam({ ...fam, relation: e.target.value })} placeholder="Parentesco" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" aria-label="Parentesco" /><input value={fam.phone} onChange={e => setFam({ ...fam, phone: e.target.value })} placeholder="Telefone" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" aria-label="Telefone do contato" /><button onClick={addFamily} className="rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white">Adicionar</button></div><div className="mt-4 space-y-2">{selected.family.map((f, i) => <div key={i} className="soft flex flex-wrap justify-between gap-2 p-3"><div><p className="font-bold text-sm">{f.name} · {f.relation}</p><p className="text-xs text-[var(--muted)] flex items-center gap-1"><Phone size={12} /> {f.phone}</p></div>{f.emergency && <span className="rounded-full bg-[#F8DEDC] px-2.5 py-1 text-xs font-bold text-[#8B2626]">Contato de emergência</span>}</div>)}{!selected.family.length && <p className="text-sm text-[var(--muted)]">Nenhum familiar ou contato cadastrado.</p>}</div></div>}
        {detailTab === "Linha do tempo" && <div className="mt-4"><div className="relative ml-2 border-l-2 border-[var(--line)] pl-5 space-y-4">{selected.timeline.map((t, i) => <div key={i} className="relative"><span className="absolute -left-[29px] top-1 h-3 w-3 rounded-full bg-[var(--primary)] ring-4 ring-[var(--primary-soft)]" /><p className="text-xs font-bold text-[var(--muted)]">{t.date} · {t.type}</p><h3 className="mt-1 font-bold">{t.title}</h3><p className="text-sm text-[var(--muted)]">{t.detail}</p></div>)}</div></div>}
      </div>
    </div>;
  }
  return <div>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-[20px] font-extrabold">Cadastro de Pacientes</h2><p className="mt-1 text-sm text-[var(--muted)]">{patients.length} pacientes · Clique em um paciente para abrir o prontuário.</p></div>
      <button onClick={() => { setShowForm(v => !v); setAllowDuplicate(false); }} className="inline-flex items-center gap-1.5 rounded-full bg-[var(--primary)] px-4 py-2.5 text-sm font-bold text-white"><UserPlus size={16} /> {showForm ? "Fechar formulário" : "Novo paciente"}</button>
    </div>
    {showForm && <section className="card mt-4 p-4 sm:p-5" aria-label="Formulário de novo paciente">
      <h3 className="font-extrabold">Novo paciente</h3><p className="mt-1 text-sm text-[var(--muted)]">Campos com * são obrigatórios.</p>
      {duplicate && <div role="alert" className="mt-4 rounded-2xl border border-[#E5A100] bg-[#FFF7D6] p-4"><p className="font-extrabold text-[#7A5600]">⚠ Possível duplicidade: paciente já cadastrado</p><p className="mt-1 text-sm text-[#7A5600]">Encontrado: <strong>{duplicate.name}</strong> · CPF {duplicate.cpf} · Nasc. {duplicate.birth.split("-").reverse().join("/")} · {duplicate.insurance} · {duplicate.profile} / {duplicate.complexity}</p><div className="mt-3 flex flex-wrap gap-2"><button onClick={() => { setShowForm(false); onSelect(duplicate.id); }} className="rounded-full bg-[var(--primary)] px-4 py-2 text-[13px] font-bold text-white">Abrir cadastro existente</button><button onClick={() => { setAllowDuplicate(true); onNotice("Você escolheu continuar mesmo assim. Confira os dados antes de cadastrar."); }} className="pill px-4 py-2 text-[13px] font-bold">Continuar mesmo assim</button></div>{allowDuplicate && <p className="mt-2 text-[13px] font-bold text-[#7A5600]">Continuar mesmo assim selecionado — o cadastro será criado ao clicar em “Cadastrar paciente”.</p>}</div>}
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="block"><span className="text-sm font-bold">Nome completo *</span><input value={form.name} onChange={e => setF("name", e.target.value)} placeholder="Nome completo" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" />{errors.name && <span className="text-xs font-bold text-[var(--danger)]">{errors.name}</span>}</label>
        <label className="block"><span className="text-sm font-bold">CPF *</span><input value={form.cpf} onChange={e => setF("cpf", e.target.value)} placeholder="000.000.000-00" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" />{errors.cpf && <span className="text-xs font-bold text-[var(--danger)]">{errors.cpf}</span>}</label>
        <label className="block"><span className="text-sm font-bold">Data de nascimento *</span><input type="date" value={form.birth} onChange={e => setF("birth", e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" />{errors.birth && <span className="text-xs font-bold text-[var(--danger)]">{errors.birth}</span>}</label>
        <label className="block"><span className="text-sm font-bold">Sexo *</span><select value={form.sex} onChange={e => setF("sex", e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm"><option>Feminino</option><option>Masculino</option><option>Outro</option></select></label>
        <label className="block"><span className="text-sm font-bold">Telefone *</span><input value={form.phone} onChange={e => setF("phone", e.target.value)} placeholder="(11) 90000-0000" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" />{errors.phone && <span className="text-xs font-bold text-[var(--danger)]">{errors.phone}</span>}</label>
        <label className="block"><span className="text-sm font-bold">E-mail</span><input type="email" value={form.email} onChange={e => setF("email", e.target.value)} placeholder="paciente@email.com" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block sm:col-span-2"><span className="text-sm font-bold">Endereço</span><input value={form.address} onChange={e => setF("address", e.target.value)} placeholder="Rua, número — bairro" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block"><span className="text-sm font-bold">Convênio *</span><select value={form.insurance} onChange={e => setF("insurance", e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm"><option>SUS</option><option>Unimed</option><option>Amil</option><option>Bradesco</option><option>Particular</option></select></label>
        <label className="block"><span className="text-sm font-bold">Carteirinha</span><input value={form.card} onChange={e => setF("card", e.target.value)} placeholder="Número da carteirinha" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block"><span className="text-sm font-bold">Responsável legal — nome</span><input value={form.guardianName} onChange={e => setF("guardianName", e.target.value)} placeholder="Nome do responsável" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block"><span className="text-sm font-bold">Responsável legal — parentesco</span><input value={form.guardianRelation} onChange={e => setF("guardianRelation", e.target.value)} placeholder="Ex.: Mãe, Filho, Esposo" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block"><span className="text-sm font-bold">Responsável legal — telefone</span><input value={form.guardianPhone} onChange={e => setF("guardianPhone", e.target.value)} placeholder="(11) 90000-0000" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
        <label className="block sm:col-span-2"><span className="text-sm font-bold">Observações</span><textarea value={form.notes} onChange={e => setF("notes", e.target.value)} rows={3} placeholder="Observações sobre o paciente…" className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm outline-none" /></label>
      </div>
      <button onClick={submit} disabled={savingPatient} className="mt-4 rounded-full bg-[var(--primary)] px-5 py-2.5 text-sm font-bold text-white disabled:opacity-50">{savingPatient ? "Cadastrando…" : "Cadastrar paciente"}</button>
    </section>}
    <div className="mt-4 grid gap-2 sm:grid-cols-[1fr_160px_160px]">
      <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Buscar por nome, CPF ou convênio…" className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-4 py-2.5 text-sm outline-none" aria-label="Buscar paciente" />
      <select value={profileFilter} onChange={e => setProfileFilter(e.target.value)} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm" aria-label="Filtrar por perfil">{profiles.map(p => <option key={p}>{p}</option>)}</select>
      <select value={complexity} onChange={e => setComplexity(e.target.value)} className="rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-2.5 text-sm" aria-label="Filtrar por complexidade"><option>Todas</option><option>Baixa</option><option>Média</option><option>Alta</option><option>Crítica</option></select>
    </div>
    <p className="mt-3 text-[13px] text-[var(--muted)]">{filtered.length} paciente(s) encontrado(s)</p>
    <div className="mt-3 space-y-3">{filtered.map(p => <article key={p.id} className="card p-4"><button onClick={() => onSelect(p.id)} className="w-full text-left"><div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="text-[17px] font-extrabold leading-snug">{p.name}</h3><p className="mt-1 text-[13px] text-[var(--muted)]">CPF {p.cpf} · Nasc. {p.birth.split("-").reverse().join("/")} · {p.phone} · {p.insurance}</p>{p.allergies.length > 0 && <p className="mt-1 text-[13px] font-bold text-[#8B2626]">ALERGIA: {p.allergies.join(", ")}</p>}</div><div className="flex gap-2"><span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${COMPLEXITY_STYLE[p.complexity]}`}>{p.complexity}</span><span className="rounded-full bg-[var(--primary-soft)] px-2.5 py-1 text-[11px] font-bold text-[var(--primary)]">{p.profile}</span></div></div></button><button onClick={() => onSelect(p.id)} className="mt-3 text-[13px] font-bold text-[var(--primary)]">Abrir prontuário →</button></article>)}{filtered.length === 0 && <p className="card p-4 text-sm text-[var(--muted)]">Nenhum paciente com esses filtros.</p>}</div>
  </div>;
}
