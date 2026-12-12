let activeChat=null, selectedImage=null;
const $=id=>document.getElementById(id);
async function api(url,opts={}){let r=await fetch(url,opts);let d=await r.json().catch(()=>({detail:"Unexpected server response"}));if(!r.ok)throw Error(d.detail||"Request failed");return d}
function form(data){let f=new FormData();Object.entries(data).forEach(([k,v])=>f.append(k,v));return f}
async function boot(){try{let me=await api('/api/me');if(!me.logged_in){$('auth').classList.remove('hidden');return}await refreshChats();}catch(e){alert(e.message)}}
async function authAction(kind){try{await api('/api/'+kind,{method:'POST',body:form({email:$('email').value,password:$('password').value})});$('auth').classList.add('hidden');await refreshChats()}catch(e){$('authError').textContent=e.message}}
async function logout(){await api('/api/logout',{method:'POST'});location.reload()}
async function refreshChats(){let chats=await api('/api/chats');$('chatList').innerHTML='';chats.forEach(c=>{let el=document.createElement('div');el.className='chat-item'+(c.id===activeChat?' active':'');el.textContent=c.title;el.onclick=()=>openChat(c.id);$('chatList').append(el)});if(!activeChat&&chats.length)await openChat(chats[0].id)}
async function newChat(){let c=await api('/api/chats',{method:'POST'});activeChat=c.id;$('messages').innerHTML='';$('welcome').classList.remove('hidden');$('toolPanel').classList.add('hidden');await refreshChats();$('prompt').focus()}
async function openChat(id){activeChat=id;$('welcome').classList.add('hidden');$('toolPanel').classList.add('hidden');let data=await api('/api/chats/'+id);$('messages').innerHTML='';data.messages.forEach(m=>addMessage(m.role,m.content));await refreshChats()}
function addMessage(role,text){$('welcome').classList.add('hidden');let row=document.createElement('div');row.className='message '+role;let av=document.createElement('div');av.className='avatar';av.textContent=role==='user'?'Y':'✦';let body=document.createElement('div');body.className='body';body.textContent=text;row.append(av,body);$('messages').append(row);$('messages').scrollTop=$('messages').scrollHeight}
function fillPrompt(t){$('prompt').value=t;$('prompt').focus()}
function imageSelected(){selectedImage=$('imageInput').files[0];$('fileLabel').textContent=selectedImage?selectedImage.name:''}
async function sendMessage(){let text=$('prompt').value.trim();if(!text&&!selectedImage)return;if(!activeChat)await newChat();$('prompt').value='';addMessage('user',text+(selectedImage?' [Image: '+selectedImage.name+']':''));$('send').disabled=true;try{let f=new FormData();f.append('chat_id',activeChat);f.append('message',text);if(selectedImage)f.append('image',selectedImage);let d=await api('/api/chat',{method:'POST',body:f});addMessage('assistant',d.answer);selectedImage=null;$('imageInput').value='';$('fileLabel').textContent='';await refreshChats()}catch(e){addMessage('assistant','Error: '+e.message)}finally{$('send').disabled=false}}
function showTool(kind) {
    $('welcome').classList.add('hidden');
    $('toolPanel').classList.remove('hidden');
    $('messages').innerHTML = '';

    const cfg = {
        notes: ['Generate study notes', 'Topic', 'Create notes'],
        quiz: ['Generate a quiz', 'Topic', 'Create quiz'],
        pdf: ['Ask a PDF', 'Question about your PDF', 'Ask question'],
        diagram: ['Create a topic-specific diagram', 'Topic', 'Generate diagram']
    }[kind];

    let html = '<h3>' + cfg[0] + '</h3>';

    if (kind === 'pdf') {
        html += '<input type="file" id="pdfFile" accept="application/pdf">';
        html += '<button id="uploadPdfButton">Upload PDF</button>';
    }

    html += '<input id="toolInput" placeholder="' + cfg[1] + '">';

    if (kind === 'notes') {
        html += '<select id="level"><option>Detailed</option><option>Short</option><option>Exam-focused</option></select>';
    }

    html += '<button id="runToolButton">' + cfg[2] + '</button>';
    html += '<div id="toolResult" class="tool-result"></div>';

    if (kind === 'notes') {
        html += '<button onclick="downloadNotes()">Download PDF</button>';
    }

    if (kind === 'diagram') {
        html += '<p>Diagram output is Mermaid syntax. Paste it into a Mermaid viewer to render.</p>';
    }

    $('toolPanel').innerHTML = html;

    $('runToolButton').addEventListener('click', () => runTool(kind));

    if (kind === 'pdf') {
        $('uploadPdfButton').addEventListener('click', uploadPdf);
    }

    window.currentTool = kind;
}
async function uploadPdf(){try{let f=new FormData();f.append('file',$('pdfFile').files[0]);let d=await api('/api/upload-pdf',{method:'POST',body:f});$('toolResult').textContent='Uploaded '+d.filename+' ('+d.characters+' characters extracted).'}catch(e){$('toolResult').textContent=e.message}}
async function runTool(kind){try{let endpoint={notes:'/api/notes',quiz:'/api/quiz',pdf:'/api/ask-pdf',diagram:'/api/diagram'}[kind];let values=kind==='pdf'?{question:$('toolInput').value}:kind==='notes'?{topic:$('toolInput').value,level:$('level').value}:kind==='quiz'?{topic:$('toolInput').value,count:10}:{topic:$('toolInput').value};let d=await api(endpoint,{method:'POST',body:form(values)});window.lastGenerated=d.content||d.answer||d.mermaid;$('toolResult').textContent=window.lastGenerated;if(kind==='notes')window.lastNotes=window.lastGenerated}catch(e){$('toolResult').textContent='Error: '+e.message}}
async function downloadNotes(){if(!window.lastNotes)return;let f=form({title:'SmartStudyAI Study Notes',content:window.lastNotes});let r=await fetch('/api/generate-pdf',{method:'POST',body:f});if(!r.ok){let d=await r.json();alert(d.detail);return}let blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='SmartStudyAI-notes.pdf';a.click();URL.revokeObjectURL(url)}
function voiceInput(){let SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR){alert('Voice input is not supported in this browser.');return}let rec=new SR();rec.lang='en-IN';rec.onresult=e=>$('prompt').value=e.results[0][0].transcript;rec.start()}
async function billing(){try{let d=await api('/api/billing/checkout',{method:'POST',body:form({plan:'pro'})});location.href=d.url}catch(e){alert(e.message)}}
boot();
