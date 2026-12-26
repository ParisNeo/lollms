const u=[{id:"png",label:"PNG",hint:"Lossless · alpha",emoji:"🖼️",extension:"png",mime:"image/png",lossy:!1},{id:"jpeg",label:"JPG",hint:"Smaller · no alpha",emoji:"📷",extension:"jpg",mime:"image/jpeg",lossy:!0,needsFlatten:!0},{id:"webp",label:"WEBP",hint:"Compact · modern",emoji:"🌐",extension:"webp",mime:"image/webp",lossy:!0},{id:"pdf",label:"PDF",hint:"Document export",emoji:"📄",extension:"pdf",lossy:!0,needsFlatten:!0}];function x(n){return u.find(e=>e.id===n)||u[0]}function w(n,e){const a=URL.createObjectURL(n),t=document.createElement("a");t.href=a,t.download=e,document.body.appendChild(t),t.click(),document.body.removeChild(t),setTimeout(()=>URL.revokeObjectURL(a),1500)}function F(n){const e=document.createElement("canvas");e.width=n.width,e.height=n.height;const a=e.getContext("2d");return a.fillStyle="#FFFFFF",a.fillRect(0,0,e.width,e.height),a.drawImage(n,0,0),e}function y(n,e=.92){return new Promise((a,t)=>{const o=n.width,r=n.height;n.toBlob(async c=>{if(!c){t(new Error("Failed to encode JPEG for PDF."));return}try{const d=new Uint8Array(await c.arrayBuffer()),p=new TextEncoder,m=[];let i=0;const g=l=>{m.push(l),i+=l.length},s=l=>g(p.encode(l)),h={};s(`%PDF-1.4
`),g(new Uint8Array([37,226,227,207,211,10])),h[1]=i,s(`1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
`),h[2]=i,s(`2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
`),h[3]=i,s(`3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${o} ${r}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>
endobj
`),h[4]=i,s(`4 0 obj
<< /Type /XObject /Subtype /Image /Width ${o} /Height ${r} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${d.length} >>
stream
`),g(d),s(`
endstream
endobj
`);const b=p.encode(`q
${o} 0 0 ${r} 0 0 cm
/Im0 Do
Q
`);h[5]=i,s(`5 0 obj
<< /Length ${b.length} >>
stream
`),g(b),s(`
endstream
endobj
`);const j=i;let f=`xref
0 6
0000000000 65535 f 
`;for(let l=1;l<=5;l++)f+=String(h[l]).padStart(10,"0")+` 00000 n 
`;s(f),s(`trailer
<< /Size 6 /Root 1 0 R >>
startxref
${j}
%%EOF
`),a(new Blob(m,{type:"application/pdf"}))}catch(d){t(d)}},"image/jpeg",e)})}function R(n){return new Promise((e,a)=>{const t=new Image,o=URL.createObjectURL(n);t.onload=()=>{URL.revokeObjectURL(o),e(t)},t.onerror=r=>{URL.revokeObjectURL(o),a(r)},t.src=o})}async function P(n,{format:e,quality:a=.92,filename:t="image"}){const o=x(e),r=await R(n),c=document.createElement("canvas");c.width=r.naturalWidth||r.width,c.height=r.naturalHeight||r.height,c.getContext("2d").drawImage(r,0,0);const d=o.needsFlatten?F(c):c,m=`${(t||"image").trim().replace(/\.[^.]+$/,"")||"image"}.${o.extension}`;if(o.id==="pdf"){const i=await y(d,a);w(i,m)}else{const i=await new Promise(g=>d.toBlob(g,o.mime,o.lossy?a:void 0));if(!i)throw new Error(`Failed to encode as ${o.label}.`);w(i,m)}return{filename:m,extension:o.extension}}export{u as E,P as e};
