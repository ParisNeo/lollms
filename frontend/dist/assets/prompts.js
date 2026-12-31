import{d as N,b as m,c as _}from"./vendor.js";import{a4 as D,aJ as F,a7 as l}from"./index.js";import"./vendor-highlight.js";import"./vendor-viz.js";const I=N("prompts",()=>{const i=D(),v=F(),o=m([]),d=m([]),f=m([]),u=m(!1),x=_(()=>{if(!Array.isArray(d.value))return{};const e={};d.value.forEach(t=>{const n=t.category||"General";e[n]||(e[n]=[]),e[n].push(t)});for(const t in e)e[t].sort((n,r)=>(n.name||"").localeCompare(r.name||""));const a={};return Object.keys(e).sort().forEach(t=>{a[t]=e[t]}),a}),w=_(()=>{if(!Array.isArray(o.value))return{};const e={};o.value.forEach(t=>{const n=t.category||"General";e[n]||(e[n]=[]),e[n].push(t)});for(const t in e)e[t].sort((n,r)=>(n.name||"").localeCompare(r.name||""));const a={};return Object.keys(e).sort().forEach(t=>{a[t]=e[t]}),a});async function y(){u.value=!0;try{const e=await l.get("/api/prompts");o.value=e.data.user_prompts||[],d.value=e.data.system_prompts||[],f.value=[{id:"default-summarize",name:"Summarize Text",description:"Extract concise summaries with selectable length and structure",content:`Provide a @<summary_length>@ summary of the following text, emphasizing the @<focus_area>@:

@<text_to_summarize>@

@<summary_length>@
title: Summary Length
type: str
options: Concise (1 paragraph), Balanced (3 key paragraphs), Detailed Bullet Points, Executive Brief
default: Balanced (3 key paragraphs)
@</summary_length>@

@<focus_area>@
title: Key Focus Area
type: str
default: Main findings and actionable conclusions
@</focus_area>@

@<text_to_summarize>@
title: Source Content
type: text
help: Paste the text or article you wish to summarize
@</text_to_summarize>@`},{id:"default-translate",name:"Translate Language",description:"Translate text to any language with selectable tone",content:`Translate the following text into @<target_language>@ using a @<translation_tone>@ tone:

@<text_to_translate>@

@<target_language>@
title: Target Language
type: str
options: English, French, Spanish, German, Italian, Portuguese, Arabic, Chinese, Japanese, Russian
default: English
@</target_language>@

@<translation_tone>@
title: Style & Tone
type: str
options: Natural & Fluent, Formal/Professional, Academic, Conversational
default: Natural & Fluent
@</translation_tone>@

@<text_to_translate>@
title: Text to Translate
type: text
@</text_to_translate>@`},{id:"default-code-review",name:"Code Review & Refactor",description:"Review source code for security, performance, and best practices",content:`Perform a thorough code review on the following @<programming_language>@ code.
Primary Goal: @<review_goal>@

\`\`\`@<programming_language>@
@<source_code>@
\`\`\`

Provide:
1. Critical bugs, edge-case failures, or security vulnerabilities
2. Performance & memory optimizations
3. Clean refactored implementation with explanations

@<programming_language>@
title: Language
type: str
options: Python, JavaScript, TypeScript, Rust, Go, C++, Java, PHP, Bash
default: Python
@</programming_language>@

@<review_goal>@
title: Review Focus
type: str
options: Security & Edge Cases, Performance & Memory, Clean Architecture (SOLID), Complete Refactoring
default: Security & Edge Cases
@</review_goal>@

@<source_code>@
title: Source Code
type: text
@</source_code>@`},{id:"default-explain-concept",name:"Explain Concept",description:"Explain any complex concept tailored to a specific audience level",content:`Explain the concept of **@<concept_name>@** as if I were a @<target_audience>@.
Depth: @<explanation_depth>@

Use intuitive real-world analogies, step-by-step logic, and clear visual examples.

@<concept_name>@
title: Concept / Topic
type: str
default: Quantum Entanglement
@</concept_name>@

@<target_audience>@
title: Target Audience
type: str
options: 5-year-old child, High School Student, University Undergrad, Senior Software Engineer, Executive
default: University Undergrad
@</target_audience>@

@<explanation_depth>@
title: Detail Depth
type: str
options: Intuitive Overview, Step-by-Step Breakdown, Mathematical & Rigorous Deep Dive
default: Step-by-Step Breakdown
@</explanation_depth>@`},{id:"default-mindmap",name:"Generate Mermaid Mindmap",description:"Convert unstructured ideas or text into an interactive MermaidJS diagram",content:`Convert the following subject into a clean, valid MermaidJS @<diagram_type>@ diagram:
Central Topic: @<central_topic>@

Context & Information:
@<source_material>@

@<diagram_type>@
title: Diagram Type
type: str
options: mindmap, flowchart TD, sequenceDiagram, classDiagram, stateDiagram-v2
default: mindmap
@</diagram_type>@

@<central_topic>@
title: Central Topic Title
type: str
default: Artificial Intelligence System Architecture
@</central_topic>@

@<source_material>@
title: Additional Details (Optional)
type: text
@</source_material>@`},{id:"default-fact-check",name:"Fact-Check & Verify",description:"Evaluate assertions, examine veracity, and verify citations",content:`Critically verify and fact-check the following claim or text excerpt:

"@<claim_text>@"

Strictness Level: @<strictness>@

Instructions:
1. Verify individual assertions against factual knowledge.
2. Note any inaccuracies, misleading figures, or missing context.
3. Provide a clear verdict (True, Mostly True, Misleading, False) with reasoning.

@<claim_text>@
title: Claim / Statement to Verify
type: text
@</claim_text>@

@<strictness>@
title: Strictness
type: str
options: Rigorous & Academic, Balanced, Fast Assessment
default: Rigorous & Academic
@</strictness>@`},{id:"default-grammar-polish",name:"Polish Grammar & Style",description:"Enhance clarity, fix grammar, and adapt vocabulary for any tone",content:`Proofread, polish, and enhance the following text in @<target_tone>@ tone:

@<draft_text>@

@<target_tone>@
title: Target Style
type: str
options: Professional & Polished, Academic Publication, Persuasive Sales Copy, Casual & Engaging
default: Professional & Polished
@</target_tone>@

@<draft_text>@
title: Draft Text
type: text
@</draft_text>@`}]}catch(e){console.error("Failed to fetch prompts:",e),o.value=[],d.value=[]}finally{u.value=!1}}async function P(e){try{const a=await l.post("/api/prompts",e);return o.value.push(a.data),o.value.sort((t,n)=>(t.name||"").localeCompare(n.name||"")),i.addNotification("Prompt saved successfully!","success"),a.data}catch(a){throw a}}async function S(e,a){try{const t=await l.put(`/api/prompts/${e}`,a),n=o.value.findIndex(r=>r.id===e);return n!==-1&&(o.value[n]=t.data),i.addNotification("Prompt updated successfully!","success"),t.data}catch(t){throw t}}async function C(e){try{await l.delete(`/api/prompts/${e}`),o.value=o.value.filter(a=>a.id!==e),i.addNotification("Prompt deleted.","success")}catch(a){throw a}}async function T(e){try{const a=await l.post("/api/prompts/generate-with-ai",{prompt:e});return v.addTask(a.data),i.addNotification(`Task '${a.data.name}' started.`,"info"),a.data}catch(a){throw a}}async function b(e,a){try{const t=await l.post("/api/prompts/share",{prompt_content:e,target_username:a});return i.addNotification(t.data.message||"Prompt shared successfully!","success"),!0}catch{return!1}}async function E(){try{const e=await l.get("/api/prompts/export"),a=JSON.stringify(e.data,null,2),t=new Blob([a],{type:"application/json"}),n=URL.createObjectURL(t),r=document.createElement("a");r.href=n,r.download=`lollms_prompts_${new Date().toISOString().slice(0,10)}.json`,r.click(),URL.revokeObjectURL(n),i.addNotification("Prompts exported successfully!","success")}catch(e){console.error("Failed to export prompts:",e),i.addNotification("Failed to export prompts.","error")}}async function A(e){return new Promise((a,t)=>{const n=new FileReader;n.onload=async r=>{try{const p=r.target.result;let s=[];const g=(e.name.split(".").pop()||"").toLowerCase();if(g==="json"){let c=JSON.parse(p);Array.isArray(c)?s=c:c&&Array.isArray(c.prompts)?s=c.prompts:c&&c.name&&c.content&&(s=[c])}else if(["md","txt"].includes(g))s=[{name:e.name.replace(/\.[^/.]+$/,"").replace(/_/g," "),content:p,description:`Imported from ${e.name}`,category:"Imported"}];else throw new Error(`Unsupported prompt file format: .${g}`);if(!s||s.length===0)throw new Error("No valid prompt templates found in file.");const h=await l.post("/api/prompts/import",{prompts:s});await y(),i.addNotification(h.data.message||`Successfully imported ${s.length} prompt(s).`,"success"),a(h.data)}catch(p){const s=p.response?.data?.detail||p.message||"Failed to import prompts.";i.addNotification(s,"error"),t(p)}},n.onerror=r=>{i.addNotification("Failed to read import file.","error"),t(r)},n.readAsText(e)})}return{userPrompts:o,systemPrompts:d,lollmsPrompts:f,isLoading:u,systemPromptsByZooCategory:x,userPromptsByCategory:w,fetchPrompts:y,createPrompt:P,updatePrompt:S,deletePrompt:C,generatePrompt:T,sharePrompt:b,exportPrompts:E,importPrompts:A}});export{I as usePromptsStore};
