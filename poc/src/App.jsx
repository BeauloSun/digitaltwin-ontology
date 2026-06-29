import React from 'react';
import { MANJU_BIZ } from './data/manju.js';
import { NodeIcon } from './icons.jsx';

export default class App extends React.Component {
  constructor(props){
    super(props);
    this.defPos = {};
    this.livePos = {};
    this.biz = MANJU_BIZ;
    this._drag = {mode:null,id:null,sx:0,sy:0,opx:0,opy:0,moved:false};
    this.state = {
      area:'system', sysTab:'architecture', plane:'both', showStreaming:true,
      tech:this.defaults(),
      positions:{}, extraNodes:[], removedNodes:{},
      pan:{x:64,y:30}, zoom:0.6, selected:null, flash:{},
      impact:null,
      flowPillar:'connect', flowStep:0, flowPlaying:false,
      router:{src:'paper',quality:'messy',volume:'low',freshness:'batch',residency:'none'},
      notes:{},
      anchor:'cement',
      prodTab:'sphere', ontoPane:'insights', selNode:null, selLink:null,
      search:'', hiddenDomains:{}, autoRotate:false,
      askVal:'', answer:null,
      descA:null, descRel:'feeds', descB:null, descKey:'', descCard:'1:N', descNote:'',
      addedEdges:{cement:[],lamp:[]}, removedEdges:{cement:[],lamp:[]},
      storageOv:{cement:{},lamp:{}}, ingestOv:{cement:{},lamp:{}},
      reviewEdits:{}, reviewCommitted:false
    };
    this.sphere={R:this.eulerR(-0.25,0.5),zoom:1,drag:null,hover:null,positions:{},sig:null,raf:0,lastT:0,screen:{}};
  }
  defaults(){return{ingestion:'fivetran',pipelineOrch:'dagster',appOrch:'temporal',streaming:'confluent',lakehouse:'iceberg',warehouse:'snowflake',docStore:'mongo',graphStore:'neo4j',vectorStore:'standalone',iac:'pulumi',auth:'workos',secrets:'vault',runtime:'kubernetes'};}

  /* ---------- persistence ---------- */
  componentDidMount(){
    try{const raw=localStorage.getItem('manju-sd-v1');if(raw){const s=JSON.parse(raw);this.setState(st=>({...st,...s,selected:null,impact:null,flowPlaying:false,selNode:null,selLink:null,answer:null,search:''}));}}catch(e){}
    this._wire();
    this.startLoop();
    requestAnimationFrame(()=>{this.applyTransforms();if(this.state.area==='system'&&this.state.sysTab==='architecture')setTimeout(()=>this.zoomFit(),60);});
  }
  componentDidUpdate(){this.applyTransforms();this.syncSphere();}
  startLoop(){if(this._raf)return;const tick=(t)=>{try{this.syncSphere();if(this._scanvas)this.drawSphere(t);}catch(e){window.__sphereErr=String(e&&e.message||e);}this._raf=requestAnimationFrame(tick);};this._raf=requestAnimationFrame(tick);}
  syncSphere(){
    const active=this.state.area==='product'&&this.state.prodTab==='sphere';
    const el=active?document.querySelector('.spherecanvas'):null;
    if(el&&el!==this._scanvas){this._scanvas=el;this.wireSphere(el);}
    else if(!el&&this._scanvas){this._scanvas=null;}
  }
  persist(){
    const{area,sysTab,plane,showStreaming,tech,positions,extraNodes,removedNodes,router,notes,anchor,prodTab,addedEdges,removedEdges,storageOv,ingestOv}=this.state;
    try{localStorage.setItem('manju-sd-v1',JSON.stringify({area,sysTab,plane,showStreaming,tech,positions,extraNodes,removedNodes,router,notes,anchor,prodTab,addedEdges,removedEdges,storageOv,ingestOv}));}catch(e){}
  }
  set(patch,cb){this.setState(patch,()=>{this.persist();cb&&cb();});}

  /* ---------- decision model ---------- */
  DECISIONS(){return[
    {id:'ingestion',layer:'Ingestion · ELT + CDC',title:'Connector & ingestion layer',def:'fivetran',options:[
      {id:'fivetran',name:'Fivetran',rat:'Fully-managed connector SaaS; broadest catalog, managed CDC. Zero infra to run.',trade:'Higher per-row cost; less control over connector internals.'},
      {id:'airbyte',name:'Airbyte (self-host)',rat:'Open-source, custom connectors, data stays in-tenant. Pairs with Debezium for log CDC.',trade:'Adds an Airbyte deployment + Debezium to operate.'},
      {id:'estuary',name:'Estuary Flow',rat:'Managed streaming-CDC with low-latency exactly-once; one tool for batch + real-time.',trade:'Smaller connector catalog than Fivetran.'}]},
    {id:'pipelineOrch',layer:'Data-pipeline orchestration',title:'Pipeline orchestrator',def:'dagster',options:[
      {id:'dagster',name:'Dagster',rat:'Asset-centric with native data lineage; ideal for the ontology asset graph.',trade:'Opinionated asset model has a learning curve.'},
      {id:'airflow',name:'Apache Airflow',rat:'Ubiquitous, huge operator ecosystem, easy hiring.',trade:'Task-centric — add OpenLineage/Marquez for lineage.'},
      {id:'prefect',name:'Prefect',rat:'Pythonic, dynamic flows, light footprint.',trade:'Task-centric — add OpenLineage/Marquez for lineage.'}]},
    {id:'appOrch',layer:'App-workflow orchestration',title:'Durable workflow engine',def:'temporal',options:[
      {id:'temporal',name:'Temporal',rat:'Durable execution for long human-in-the-loop onboarding; battle-tested.',trade:'Run a Temporal cluster (or Temporal Cloud).'},
      {id:'restate',name:'Restate',rat:'Lightweight durable execution; single binary, fast to stand up.',trade:'Younger ecosystem and smaller community.'}]},
    {id:'streaming',layer:'Streaming backbone · opt-in',title:'Event streaming backbone',def:'confluent',options:[
      {id:'confluent',name:'Confluent (Kafka)',rat:'Managed Kafka; richest connector + ksqlDB ecosystem.',trade:'Premium pricing for low-volume tenants.'},
      {id:'redpanda',name:'Redpanda',rat:'Kafka-API compatible, ZooKeeper-free, BYOC/self-host; lower ops.',trade:'Smaller managed ecosystem than Confluent.'}]},
    {id:'lakehouse',layer:'Lakehouse table format',title:'Open table format',def:'iceberg',options:[
      {id:'iceberg',name:'Apache Iceberg',rat:'Vendor-neutral, broad engine support; pairs with Snowflake + Open Catalog.',trade:'Needs a REST catalog service.'},
      {id:'delta',name:'Delta Lake',rat:'Mature on Databricks; UniForm gives Iceberg interop.',trade:'Nudges the warehouse toward Databricks + Unity Catalog.'}]},
    {id:'warehouse',layer:'Warehouse · analytics engine',title:'Analytics engine',def:'snowflake',options:[
      {id:'snowflake',name:'Snowflake',rat:'Low-ops elastic warehouse; pairs with Iceberg + Open Catalog.',trade:'Compute cost at scale; separate catalog node.'},
      {id:'databricks',name:'Databricks',rat:'Lakehouse + Delta + Unity Catalog in one; strong ML/Spark.',trade:'Subsumes catalog & part of the lakehouse — forces Delta.'}]},
    {id:'docStore',layer:'Document · semi-structured store',title:'Document store',def:'mongo',options:[
      {id:'mongo',name:'MongoDB Atlas',rat:'Flexible schema for OCR-d ledgers & messy docs; Atlas Vector Search built in.',trade:'A separate store to run alongside the graph.'},
      {id:'consolidated',name:'Consolidated (multi-model)',rat:'Fold docs into the graph store when it is multi-model (ArangoDB).',trade:'Only valid when the graph store is ArangoDB.'}]},
    {id:'graphStore',layer:'Ontology graph store',title:'Knowledge-graph store',def:'neo4j',options:[
      {id:'neo4j',name:'Neo4j Aura',rat:'Mature graph algorithms + native vector index; keeps stores clean & separate.',trade:'Doc + vector live in separate services.'},
      {id:'arango',name:'ArangoDB',rat:'Multi-model: document + graph + vector in one — consolidates the data plane.',trade:'Fewer specialised graph-algo libraries than Neo4j.'},
      {id:'falkor',name:'FalkorDB',rat:'In-memory, very low latency — great for big interactive sphere graphs.',trade:'Smaller ecosystem; in-memory sizing discipline.'}]},
    {id:'vectorStore',layer:'Vector store · GraphRAG',title:'Embedding / vector store',def:'standalone',options:[
      {id:'standalone',name:'Standalone (pgvector / Pinecone)',rat:'Dedicated ANN index, independent scaling.',trade:'One more service in the data plane.'},
      {id:'mongoatlas',name:'MongoDB Atlas Vector',rat:'Reuse the document store — no separate vector service.',trade:'Requires MongoDB as the document store.'},
      {id:'ingraph',name:'In-graph index',rat:'Vectors inside Neo4j / ArangoDB next to the graph.',trade:'Couples vector scaling to the graph store.'}]},
    {id:'iac',layer:'IaC · provisioning',title:'Provisioning engine',def:'pulumi',options:[
      {id:'pulumi',name:'Pulumi Automation API',rat:'IaC as a library, driven by the agent; best fit for per-customer stacks.',trade:'Pulumi-flavoured providers & state.'},
      {id:'terraform',name:'Terraform / OpenTofu',rat:'Industry standard; shell out via terraform-exec/CDKTF.',trade:'Adds a remote state backend to run.'},
      {id:'crossplane',name:'Crossplane',rat:'Kubernetes-native control loops; resources as CRDs reconciled continuously.',trade:'Requires a Kubernetes control plane — forces the runtime.'}]},
    {id:'auth',layer:'B2B auth · SSO · SCIM',title:'Identity provider',def:'workos',options:[
      {id:'workos',name:'WorkOS',rat:'Enterprise SSO + SCIM directory sync out of the box; B2B-first.',trade:'Per-connection pricing.'},
      {id:'auth0',name:'Auth0',rat:'Mature, flexible rules/actions, broad protocol support.',trade:'Enterprise SSO/SCIM at higher tiers.'},
      {id:'clerk',name:'Clerk',rat:'Fast DX, polished prebuilt UI components.',trade:'Younger on deep enterprise SCIM breadth.'}]},
    {id:'secrets',layer:'Secrets · credential vault',title:'Secrets management',def:'vault',options:[
      {id:'vault',name:'HashiCorp Vault',rat:'Dynamic secrets, leasing, cloud-agnostic; holds customer source creds.',trade:'A Vault cluster to operate.'},
      {id:'managed',name:'Cloud Secrets Manager',rat:'Fully managed (AWS/GCP); no node to run.',trade:'Less dynamic-secret depth; some cloud coupling.'}]},
    {id:'runtime',layer:'Control-plane runtime',title:'Control-plane runtime',def:'kubernetes',options:[
      {id:'kubernetes',name:'Kubernetes',rat:'Portable control plane; required if Crossplane is chosen.',trade:'Cluster ops overhead.'},
      {id:'serverless',name:'Serverless containers',rat:'ECS Fargate / Cloud Run — no cluster to manage; cheaper at low scale.',trade:'Not compatible with Crossplane reconcilers.'}]}
  ];}
  /* ordered layer bands rendered as dotted zone boxes around their nodes */
  LAYERS(){return[
    {id:'frontend',name:'Frontend · UI',color:'#5aa6ff'},
    {id:'middle',name:'Middle Layer · Control Plane',color:'#e7b24d'},
    {id:'agentic',name:'Agentic Layer',color:'#a78bfa'},
    {id:'processing',name:'Backend Processors',color:'#3fe3d6'},
    {id:'storage',name:'Cloud Databases & Storage',color:'#3fd99b'}
  ];}
  LOCKED(){return[
    {id:'llm',layer:'Reasoning · LLM',title:'Primary LLM',name:'Claude (Opus 4.8)',why:'OCR-JSON parsing, schema inference, relationship reasoning, storage routing and GraphRAG — one model across the spine.'},
    {id:'sphere',layer:'3D ontology · POC',title:'Sphere renderer',name:'react-force-graph (Three.js)',why:'Signature rotatable data-topology sphere; the locked POC visualisation.'},
    {id:'ocr',layer:'OCR · external',title:'OCR partner',name:'Contracted partner API',why:'Black-box service with a fixed JSON contract; not evaluated or swapped here.'}
  ];}
  optName(dec,id){const d=this.DECISIONS().find(x=>x.id===dec);if(!d)return id;const o=d.options.find(x=>x.id===id);return o?o.name:id;}
  decTitle(dec){const d=this.DECISIONS().find(x=>x.id===dec);return d?d.title:dec;}

  /* resolve forced dependencies; returns {c, adj:[[key,name,reason,conflict]]} */
  resolve(raw){
    const c={...raw};const adj=[];
    if(c.iac==='crossplane'&&c.runtime!=='kubernetes'){c.runtime='kubernetes';adj.push(['runtime','Kubernetes','Crossplane requires a Kubernetes control plane',true]);}
    if(c.warehouse==='databricks'&&c.lakehouse!=='delta'){c.lakehouse='delta';adj.push(['lakehouse','Delta Lake','Databricks is Delta-native via Unity Catalog',false]);}
    if(c.lakehouse==='delta'&&c.warehouse==='snowflake'){c.warehouse='databricks';adj.push(['warehouse','Databricks','Delta Lake pairs natively with Databricks + Unity Catalog',false]);}
    if(c.graphStore==='arango'){
      if(c.docStore!=='consolidated'){c.docStore='consolidated';adj.push(['docStore','Consolidated (multi-model)','ArangoDB folds documents into the graph store',false]);}
      if(c.vectorStore!=='ingraph'){c.vectorStore='ingraph';adj.push(['vectorStore','In-graph index','Vectors live inside the multi-model store',false]);}
    }else{
      if(c.docStore==='consolidated'){c.docStore='mongo';adj.push(['docStore','MongoDB Atlas','Separate document store — graph store is not multi-model',false]);}
    }
    if(c.vectorStore==='mongoatlas'&&c.docStore!=='mongo'){c.vectorStore='ingraph';adj.push(['vectorStore','In-graph index','Atlas Vector needs MongoDB; using the graph index instead',false]);}
    return{c,adj};
  }

  /* ---------- architecture graph ---------- */
  NODE_DEFS(){return[
    {id:'cp-app',pl:'control',g:'frontend',layer:'frontend',x:40,y:60,fixed:'Operator Webapp',sub:'React console',what:'The FDE & customer console — connect sources, author relationships, review insights.'},
    {id:'cp-desktop',pl:'control',g:'frontend',layer:'frontend',x:40,y:210,fixed:'Desktop Application',sub:'Electron / Tauri client',what:'Native desktop client for FDEs — offline-capable onboarding, local document capture and review.'},
    {id:'cp-auth',pl:'control',g:'security',layer:'middle',x:320,y:210,tech:'auth',sub:'SSO / SCIM',what:'B2B identity: enterprise SSO and directory sync for customer staff.'},
    {id:'cp-api',pl:'control',g:'control',layer:'middle',x:320,y:60,fixed:'Control Plane API',sub:'FastAPI services',what:'Multi-tenant control plane orchestrating all single-tenant data planes.'},
    {id:'cp-agent',pl:'control',g:'process',layer:'agentic',x:820,y:60,fixed:'Onboarding Agent',sub:'Claude Opus 4.8',what:'Drives schema inference, relationship reasoning and the storage router.'},
    {id:'cp-temporal',pl:'control',g:'control',layer:'middle',x:540,y:60,tech:'appOrch',sub:'Durable workflows',what:'Long-running, human-in-the-loop onboarding workflows with retries & signals.'},
    {id:'cp-provisioner',pl:'control',g:'provision',layer:'middle',x:540,y:210,tech:'iac',sub:'Programmatic IaC',what:'Stands up each customer\u2019s isolated data plane from code.'},
    {id:'cp-runtime',pl:'control',g:'control',layer:'middle',x:320,y:360,tech:'runtime',sub:'Control-plane runtime',what:'Hosts the control-plane services.'},
    {id:'cp-vault',pl:'control',g:'security',layer:'middle',x:320,y:510,tech:'secrets',sub:'Customer credentials',what:'Vaults scoped source credentials and managed-resource secrets.',cond:c=>c.secrets==='vault'},
    {id:'dp-reconciler',pl:'control',g:'provision',layer:'middle',x:540,y:360,fixed:'Reconcilers (CRDs)',sub:'Control loops',what:'Crossplane reconciles managed resources as Kubernetes CRDs.',cond:c=>c.iac==='crossplane'},
    {id:'dp-statebackend',pl:'control',g:'provision',layer:'middle',x:540,y:510,fixed:'Remote State Backend',sub:'S3 + lock table',what:'Terraform/OpenTofu remote state with locking.',cond:c=>c.iac==='terraform'},
    {id:'dp-ocr',pl:'data',g:'external',layer:'processing',x:1320,y:60,fixed:'OCR Partner API',sub:'Black-box \u2192 JSON',what:'External contracted OCR; returns JSON for hand-written docs.'},
    {id:'dp-ingest',pl:'data',g:'ingest',layer:'processing',x:1320,y:210,tech:'ingestion',sub:'Connectors / ELT+CDC',what:'Pulls Excel/CSV, databases, S3 and SaaS into the landing zone.'},
    {id:'dp-iot',pl:'data',g:'stream',layer:'processing',x:1540,y:60,tier:'stream',fixed:'IoT Gateway',sub:'MQTT ingest',what:'Sensor/PLC telemetry over MQTT (opt-in streaming tier).'},
    {id:'dp-parse',pl:'data',g:'process',layer:'agentic',x:820,y:210,fixed:'LLM Parse + Schema',sub:'Claude \u2192 typed dataset',what:'Parses OCR JSON into structured datasets with inferred schema & keys.'},
    {id:'dp-debezium',pl:'data',g:'ingest',layer:'processing',x:1540,y:210,fixed:'Debezium CDC',sub:'Log-based capture',what:'Change-data-capture for the self-hosted Airbyte path.',cond:c=>c.ingestion==='airbyte'},
    {id:'dp-streaming',pl:'data',g:'stream',layer:'processing',x:1540,y:360,tier:'stream',tech:'streaming',sub:'Event backbone',what:'Durable event log for streaming/IoT ingestion.'},
    {id:'dp-review',pl:'data',g:'process',layer:'agentic',x:820,y:360,fixed:'Human Review',sub:'FDE + customer SME',what:'First-class review/approval of parsed schema & relationships.'},
    {id:'dp-flink',pl:'data',g:'stream',layer:'processing',x:1540,y:510,tier:'stream',fixed:'Stream Processing',sub:'Apache Flink',what:'Transforms event streams before they land.'},
    {id:'dp-landing',pl:'data',g:'storage',layer:'storage',x:1820,y:60,fixed:'Object Landing (S3)',sub:'Raw zone',what:'Scoped-credential landing zone for all raw inputs.'},
    {id:'dp-router',pl:'data',g:'process',layer:'agentic',x:1040,y:60,fixed:'Storage Router',sub:'Claude + rules',what:'Decides connect-in-place vs ingest-and-store, and the target store.'},
    {id:'dp-pipeline',pl:'data',g:'process',layer:'processing',x:1320,y:360,tech:'pipelineOrch',sub:'Asset pipelines',what:'Builds curated tables/assets feeding the ontology.'},
    {id:'dp-lineage',pl:'data',g:'process',layer:'processing',x:1320,y:510,fixed:'OpenLineage / Marquez',sub:'Lineage service',what:'External lineage capture when the orchestrator lacks native lineage.',cond:c=>c.pipelineOrch!=='dagster'},
    {id:'dp-lake',pl:'data',g:'storage',layer:'storage',x:1820,y:210,tech:'lakehouse',sub:'Lakehouse tables',what:'Open table format for relational/analytic data.'},
    {id:'dp-mongo',pl:'data',g:'storage',layer:'storage',x:2040,y:60,tech:'docStore',sub:'Messy / doc data',what:'Stores OCR-d ledgers and semi-structured documents.',cond:c=>c.docStore==='mongo'},
    {id:'dp-warehouse',pl:'data',g:'storage',layer:'storage',x:1820,y:360,tech:'warehouse',sub:'Analytics engine',what:'Query engine over the lakehouse tables.'},
    {id:'dp-catalog',pl:'data',g:'storage',layer:'storage',x:1820,y:510,fixed:'Table Catalog',sub:'Catalog + lineage',what:'REST catalog governing table metadata.',cond:c=>c.warehouse!=='databricks',label:c=>'Open Catalog (Polaris)'},
    {id:'dp-vector',pl:'data',g:'storage',layer:'storage',x:2040,y:210,fixed:'Vector Store',sub:'GraphRAG embeddings',what:'ANN index for retrieval over graph context.',cond:c=>c.vectorStore==='standalone'},
    {id:'dp-graph',pl:'data',g:'graph',layer:'storage',x:2040,y:360,tech:'graphStore',sub:'Ontology graph',what:'The living knowledge graph — the semantic layer.'},
    {id:'dp-insight',pl:'data',g:'graph',layer:'agentic',x:1040,y:210,fixed:'Insight Engine',sub:'Graph algos + GraphRAG',what:'Centrality, impact paths, silos, anomalies + cited NL answers.'}
  ];}
  EDGE_DEFS(){return[
    {f:'cp-app',t:'cp-api'},{f:'cp-desktop',t:'cp-api'},{f:'cp-auth',t:'cp-api'},{f:'cp-api',t:'cp-agent'},
    {f:'cp-api',t:'cp-temporal',k:'orch'},{f:'cp-api',t:'cp-provisioner',k:'prov'},
    {f:'cp-runtime',t:'cp-api',k:'prov'},
    {f:'cp-vault',t:'cp-provisioner',k:'prov',cond:c=>c.secrets==='vault'},
    {f:'cp-provisioner',t:'dp-reconciler',k:'prov',cond:c=>c.iac==='crossplane'},
    {f:'cp-provisioner',t:'dp-statebackend',k:'prov',cond:c=>c.iac==='terraform'},
    {f:'cp-temporal',t:'dp-review',k:'orch'},{f:'cp-temporal',t:'dp-router',k:'orch'},
    {f:'cp-agent',t:'dp-router',k:'orch'},{f:'cp-agent',t:'dp-graph',k:'orch'},
    {f:'cp-provisioner',t:'dp-warehouse',k:'prov'},{f:'cp-provisioner',t:'dp-graph',k:'prov'},
    {f:'cp-provisioner',t:'dp-mongo',k:'prov',cond:c=>c.docStore==='mongo'},
    {f:'dp-ocr',t:'dp-parse'},{f:'dp-parse',t:'dp-review'},{f:'dp-review',t:'dp-landing'},
    {f:'dp-ingest',t:'dp-landing'},
    {f:'dp-debezium',t:'dp-streaming',cond:c=>c.ingestion==='airbyte'},
    {f:'dp-landing',t:'dp-router'},
    {f:'dp-router',t:'dp-lake'},{f:'dp-router',t:'dp-warehouse'},
    {f:'dp-router',t:'dp-mongo',cond:c=>c.docStore==='mongo'},
    {f:'dp-router',t:'dp-graph',cond:c=>c.docStore==='consolidated'},
    {f:'dp-pipeline',t:'dp-lake',k:'orch'},{f:'dp-pipeline',t:'dp-warehouse',k:'orch'},
    {f:'dp-pipeline',t:'dp-lineage',k:'orch',cond:c=>c.pipelineOrch!=='dagster'},
    {f:'dp-lake',t:'dp-catalog',cond:c=>c.warehouse!=='databricks'},
    {f:'dp-lake',t:'dp-warehouse'},{f:'dp-lake',t:'dp-graph'},
    {f:'dp-mongo',t:'dp-graph',cond:c=>c.docStore==='mongo'},
    {f:'dp-warehouse',t:'dp-graph'},
    {f:'dp-graph',t:'dp-vector',cond:c=>c.vectorStore==='standalone'},
    {f:'dp-vector',t:'dp-insight',cond:c=>c.vectorStore==='standalone'},
    {f:'dp-graph',t:'dp-insight'},
    {f:'dp-iot',t:'dp-streaming',tier:'stream'},{f:'dp-streaming',t:'dp-flink',tier:'stream'},
    {f:'dp-flink',t:'dp-lake',tier:'stream'},{f:'dp-flink',t:'dp-mongo',tier:'stream',cond:c=>c.docStore==='mongo'}
  ];}

  nodeLabel(def,c){if(def.tech)return this.optName(def.tech,c[def.tech]);if(def.label)return def.label(c);return def.fixed;}
  graphNodes(c,withStream){
    const out=[];
    this.NODE_DEFS().forEach(d=>{
      if(this.state.removedNodes[d.id])return;
      if(d.cond&&!d.cond(c))return;
      if(d.tier==='stream'&&!withStream)return;
      out.push({...d,label:this.nodeLabel(d,c)});
    });
    (this.state.extraNodes||[]).forEach(d=>{if(!this.state.removedNodes[d.id])out.push({...d,label:d.fixed,extra:true});});
    return out;
  }
  graphIds(c,withStream){const m={};this.graphNodes(c,withStream).forEach(n=>m[n.id]=n.label);return m;}

  /* ---------- choice swap + impact ---------- */
  pickOption(dec,opt){
    const oldRaw={...this.state.tech};
    if(oldRaw[dec]===opt){return;}
    const oldR=this.resolve(oldRaw).c;
    const newRaw={...oldRaw,[dec]:opt};
    const res=this.resolve(newRaw);const newC=res.c;
    const stream=this.state.showStreaming;
    const before=this.graphIds(oldR,stream),after=this.graphIds(newC,stream);
    const changes=[];const flash={};
    Object.keys(after).forEach(id=>{if(!(id in before)){changes.push({t:'add',s:'+',txt:after[id]});flash[id]=1;}});
    Object.keys(before).forEach(id=>{if(!(id in after)){changes.push({t:'rem',s:'\u2212',txt:before[id]});}});
    Object.keys(after).forEach(id=>{if(id in before&&before[id]!==after[id]){changes.push({t:'mod',s:'~',txt:before[id]+'  \u2192  '+after[id]});flash[id]=1;}});
    const deps=[];
    Object.keys(newC).forEach(k=>{if(k!==dec&&oldR[k]!==newC[k]){const a=res.adj.find(x=>x[0]===k);deps.push({t:a&&a[3]?'conf':'dep',s:a&&a[3]?'!':'~',txt:this.decTitle(k)+' \u2192 '+this.optName(k,newC[k])+(a?'  ('+a[2]+')':'')});}});
    const notes=this.affectedNotes(dec,newC,oldR);
    const fromLabel={a:this.optName(dec,oldRaw[dec]),b:this.optName(dec,opt)};
    this.set({tech:newC,flash,impact:{dec,title:this.decTitle(dec),from:fromLabel,changes,deps,notes}});
    clearTimeout(this._flashT);this._flashT=setTimeout(()=>this.set({flash:{}}),2000);
  }
  affectedNotes(dec,c,oldR){
    const map={ingestion:['Lineage & ops','Continuous ingestion'],pipelineOrch:['Lineage & ops'],appOrch:['Reliability'],streaming:['Cost & right-sizing','Continuous ingestion'],lakehouse:['Storage consolidation'],warehouse:['Storage consolidation'],docStore:['Storage consolidation','Ontology model'],graphStore:['Ontology model','Storage consolidation'],vectorStore:['Storage consolidation'],iac:['Provisioning & tenancy'],auth:['Security & tenancy'],secrets:['Security & tenancy'],runtime:['Provisioning & tenancy']};
    const set=new Set(map[dec]||[]);
    Object.keys(c).forEach(k=>{if(oldR[k]!==c[k]&&map[k])map[k].forEach(n=>set.add(n));});
    return[...set];
  }

  /* ---------- layout / transforms ---------- */
  effPos(id){return this.livePos[id]||this.state.positions[id]||this.defPos[id]||{x:0,y:0};}
  ensureDefaults(){const XS=1.55,YS=1.62;const all=[...this.NODE_DEFS(),...(this.state.extraNodes||[])];all.forEach(d=>{if(!this.defPos[d.id]){const ex=String(d.id).startsWith('x-');this.defPos[d.id]={x:(d.x||0)*(ex?1:XS),y:(d.y||0)*(ex?1:YS)};}});}
  applyTransforms(){
    this.ensureDefaults();
    const world=this._world;if(!world)return;
    const{pan,zoom}=this.state;
    world.style.transform=`translate(${pan.x}px,${pan.y}px) scale(${zoom})`;
    const NW=236,NH=104;
    const zb={};
    world.querySelectorAll('.anode').forEach(el=>{
      const p=this.effPos(el.dataset.id);el.style.transform=`translate(${p.x}px,${p.y}px)`;
      const lay=el.dataset.layer;
      if(lay){const g=zb[lay]||(zb[lay]={x0:1e9,y0:1e9,x1:-1e9,y1:-1e9});
        if(p.x<g.x0)g.x0=p.x;if(p.y<g.y0)g.y0=p.y;if(p.x+NW>g.x1)g.x1=p.x+NW;if(p.y+NH>g.y1)g.y1=p.y+NH;}
    });
    const PX=30,PT=40,PB=26;
    world.querySelectorAll('.zonebox').forEach(el=>{
      const g=zb[el.dataset.zone];
      if(!g||g.x0>g.x1){el.style.display='none';return;}
      el.style.display='block';
      el.style.left=(g.x0-PX)+'px';el.style.top=(g.y0-PT)+'px';
      el.style.width=(g.x1-g.x0+PX*2)+'px';el.style.height=(g.y1-g.y0+PT+PB)+'px';
    });
    const center=id=>{const p=this.effPos(id);return{x:p.x+NW/2,y:p.y+NH/2};};
    this._edges&&this._edges.querySelectorAll('path[data-edge]').forEach(pa=>{
      const[f,t]=pa.dataset.edge.split('__');const a=center(f),b=center(t);
      const dx=Math.max(46,Math.abs(b.x-a.x)/2);
      pa.setAttribute('d',`M ${a.x} ${a.y} C ${a.x+dx} ${a.y} ${b.x-dx} ${b.y} ${b.x} ${b.y}`);
    });
  }
  autoLayout(){this.livePos={};this.set({positions:{}});}
  zoomBy(f,cx,cy){
    const c=this._canvas;const r=c?c.getBoundingClientRect():{left:0,top:0,width:900,height:600};
    cx=cx==null?r.width/2:cx;cy=cy==null?r.height/2:cy;
    const{pan,zoom}=this.state;const nz=Math.min(1.8,Math.max(0.3,zoom*f));
    const wx=(cx-pan.x)/zoom,wy=(cy-pan.y)/zoom;
    this.set({zoom:nz,pan:{x:cx-wx*nz,y:cy-wy*nz}});
  }
  zoomFit(){
    const c=this._canvas;if(!c)return;const r=c.getBoundingClientRect();
    const ns=this.graphNodes(this.resolve(this.state.tech).c,this.state.showStreaming);
    let minX=1e9,minY=1e9,maxX=-1e9,maxY=-1e9;
    ns.forEach(n=>{const p=this.effPos(n.id);minX=Math.min(minX,p.x);minY=Math.min(minY,p.y);maxX=Math.max(maxX,p.x+236);maxY=Math.max(maxY,p.y+104);});
    if(minX>maxX)return;const pad=70;const gw=maxX-minX+pad*2,gh=maxY-minY+pad*2;
    const zoom=Math.max(0.32,Math.min(1.1,Math.min(r.width/gw,r.height/gh)));
    this.set({zoom,pan:{x:(r.width-gw*zoom)/2-(minX-pad)*zoom,y:(r.height-gh*zoom)/2-(minY-pad)*zoom}});
  }

  /* ---------- pointer wiring ---------- */
  _wire(){
    const c=this._canvas;if(!c)return;
    if(!c._awired){c._awired=true;c.addEventListener('pointerdown',this._onDown);c.addEventListener('wheel',this._onWheel,{passive:false});}
    if(!this._winWired){this._winWired=true;window.addEventListener('pointermove',this._onMove);window.addEventListener('pointerup',this._onUp);}
  }
  _onDown=(e)=>{
    const c=this._canvas;if(!c)return;const d=this._drag;
    const node=e.target.closest('.anode');
    if(node){d.mode='node';d.id=node.dataset.id;const p=this.effPos(d.id);d.opx=p.x;d.opy=p.y;d.sx=e.clientX;d.sy=e.clientY;d.moved=false;c.classList.add('grab');e.preventDefault();}
    else if(!e.target.closest('.detail,.zoomctl,.hint,.archtop')){d.mode='pan';d.sx=e.clientX;d.sy=e.clientY;d.opx=this.state.pan.x;d.opy=this.state.pan.y;d.moved=false;c.classList.add('grab');}
  };
  _onMove=(e)=>{
    const d=this._drag;if(!d.mode)return;const dx=e.clientX-d.sx,dy=e.clientY-d.sy;
    if(Math.abs(dx)+Math.abs(dy)>3)d.moved=true;
    if(d.mode==='node'){const z=this.state.zoom;this.livePos[d.id]={x:d.opx+dx/z,y:d.opy+dy/z};this.applyTransforms();}
    else if(d.mode==='pan'){this.state.pan.x=d.opx+dx;this.state.pan.y=d.opy+dy;this.applyTransforms();}
  };
  _onUp=(e)=>{
    const d=this._drag;const c=this._canvas;
    if(d.mode==='node'){if(d.moved){this.set({positions:{...this.state.positions,[d.id]:this.livePos[d.id]}});delete this.livePos[d.id];}else{this.selectNode(d.id);}}
    else if(d.mode==='pan'){if(d.moved)this.set({pan:{...this.state.pan}});else if(!e.target.closest('.anode'))this.closeNode();}
    d.mode=null;d.id=null;c&&c.classList.remove('grab');
  };
  _onWheel=(e)=>{
    const c=this._canvas;if(!c)return;e.preventDefault();const r=c.getBoundingClientRect();this.zoomBy(e.deltaY<0?1.1:0.9,e.clientX-r.left,e.clientY-r.top);
  };
  selectNode(id){const all=[...this.NODE_DEFS(),...(this.state.extraNodes||[])];const d=all.find(x=>x.id===id);if(!d)return;this.set({selected:id});}
  closeNode(){if(this.state.selected)this.set({selected:null});}
  editLabel(e){const id=this.state.selected;const ex=(this.state.extraNodes||[]).map(n=>n.id===id?{...n,fixed:e.target.value}:n);if((this.state.extraNodes||[]).some(n=>n.id===id))this.set({extraNodes:ex});else this.set({positions:{...this.state.positions},_lbl:{...(this.state._lbl||{}),[id]:e.target.value}});}
  deleteNode(){const id=this.state.selected;if(!id)return;if((this.state.extraNodes||[]).some(n=>n.id===id))this.set({extraNodes:this.state.extraNodes.filter(n=>n.id!==id),selected:null});else this.set({removedNodes:{...this.state.removedNodes,[id]:1},selected:null});}
  addNode(){const id='x-'+Date.now();const p=this.state.pan,z=this.state.zoom;const x=(120-p.x)/z,y=(120-p.y)/z;const nd={id,pl:this.state.plane==='control'?'control':'data',g:'process',layer:this.state.plane==='control'?'middle':'processing',x,y,fixed:'New component',sub:'Describe role',what:'Custom node added in the explorer.'};this.defPos[id]={x,y};this.set({extraNodes:[...(this.state.extraNodes||[]),nd],selected:id});}

  /* ---------- flows ---------- */
  PILLARS(){return[
    {id:'connect',ix:'PILLAR 1',name:'Connect \u00b7 OCR \u00b7 Parse',steps:[
      {name:'Capture source',desc:'Upload Excel/CSV, connect DB/S3, or scan paper docs.',tech:'Webapp + connectors'},
      {name:'OCR partner',desc:'Scanned image/PDF \u2192 partner OCR returns JSON.',tech:'OCR API (black-box)'},
      {name:'LLM parse',desc:'Claude turns OCR JSON into a typed dataset + inferred schema.',tech:'Claude Opus 4.8'},
      {name:'Human review',desc:'FDE + SME correct schema, keys & types, then commit.',tech:'Temporal review step'},
      {name:'Land',desc:'Committed dataset lands in the scoped object zone.',tech:'S3 landing'}
    ]},
    {id:'describe',ix:'PILLAR 2',name:'Describe \u2192 Ontology',steps:[
      {name:'Per-dataset note',desc:'Describe each dataset in guard-railed language.',tech:'Templated authoring'},
      {name:'Relationship templates',desc:'\u201cA feeds B on key with cardinality\u201d + free text.',tech:'Guard-rails + free text'},
      {name:'LLM types it',desc:'Claude emits typed objects, link types, join keys.',tech:'Claude \u2192 typed ontology'},
      {name:'Build graph',desc:'Typed links written to the ontology graph store.',tech:'Graph store'},
      {name:'Render sphere',desc:'3D topology renders; islands allowed.',tech:'react-force-graph'}
    ]},
    {id:'route',ix:'PILLAR 3',name:'Storage Route \u2192 Provision',steps:[
      {name:'Profile dataset',desc:'Source type, structure, volume, freshness, residency.',tech:'Profiler'},
      {name:'Router decides',desc:'Connect-in-place vs ingest-and-store + target store.',tech:'Claude + rules'},
      {name:'Plan preview',desc:'Show the provisioning plan before apply.',tech:'IaC plan'},
      {name:'Provision',desc:'Create managed resources in the customer stack.',tech:'Provisioner'},
      {name:'Bind & verify',desc:'Wire credentials via the vault; verify health.',tech:'Secrets vault'}
    ]},
    {id:'flow',ix:'PILLAR 4',name:'Continuous Ingestion',steps:[
      {name:'Pick mode',desc:'Re-scan paper, file drop, DB CDC, batch ELT, or IoT.',tech:'Per-dataset config'},
      {name:'Capture change',desc:'Scheduled jobs or log-based CDC capture new data.',tech:'CDC / scheduler'},
      {name:'Stream (opt-in)',desc:'IoT \u2192 broker \u2192 stream processing for real-time.',tech:'Kafka + Flink'},
      {name:'Merge',desc:'Idempotent upserts into lakehouse / document store.',tech:'Pipeline orchestrator'},
      {name:'Freshness',desc:'Track lag & freshness; backfill on schema drift.',tech:'Observability'}
    ]}
  ];}
  flowPlay(){if(this.state.flowPlaying){this.set({flowPlaying:false});clearInterval(this._flowT);return;}
    this.set({flowPlaying:true,flowStep:this.state.flowStep>=this.curPillar().steps.length?0:this.state.flowStep});
    this._flowT=setInterval(()=>{const max=this.curPillar().steps.length;if(this.state.flowStep>=max){clearInterval(this._flowT);this.set({flowPlaying:false});}else this.set({flowStep:this.state.flowStep+1});},900);
  }
  curPillar(){return this.PILLARS().find(p=>p.id===this.state.flowPillar);}
  flowStepFn(){const max=this.curPillar().steps.length;this.set({flowStep:Math.min(max,this.state.flowStep+1)});}
  flowReset(){clearInterval(this._flowT);this.set({flowStep:0,flowPlaying:false});}
  pickPillar(id){clearInterval(this._flowT);this.set({flowPillar:id,flowStep:0,flowPlaying:false});}

  /* ---------- router ---------- */
  routerCfg(){return[
    {id:'src',label:'Source type',options:[['paper','Paper / scanned'],['db','Existing database'],['s3','S3 bucket'],['saas','SaaS app'],['files','Loose files']]},
    {id:'quality',label:'Structure quality',options:[['messy','Messy / ad-hoc'],['semi','Semi-structured'],['clean','Clean relational']]},
    {id:'volume',label:'Volume',options:[['low','Low'],['mid','Medium'],['high','High']]},
    {id:'freshness',label:'Freshness need',options:[['batch','Batch'],['cdc','Near-real-time'],['stream','Streaming']]},
    {id:'residency',label:'Residency / control',options:[['none','No constraint'],['inplace','Must stay in source'],['region','Region-locked']]}
  ];}
  routerResult(){
    const r=this.state.router,t=this.state.tech;
    const inPlace=(r.src==='db'||r.src==='s3'||r.src==='saas')&&r.quality!=='messy'&&r.residency!=='none';
    let verdict,reason,target,targetWhy,mode;
    if(inPlace){verdict='Connect in place';reason='The source is already a governed modern store with adequate structure and a residency constraint — take scoped read credentials rather than copying data.';target=r.src==='s3'?'Customer S3 (read-only)':r.src==='db'?'Customer database (read replica)':'SaaS API (scoped token)';targetWhy='No new managed storage provisioned; lineage references the external source.';}
    else{verdict='Ingest & store';reason=r.quality==='messy'||r.src==='paper'?'Messy or non-digital data needs parsing and a flexible schema before it is usable — store it in the managed plane.':'Volume/freshness or lack of a governed source favours pulling the data into the managed plane.';
      if(r.src==='paper'||r.quality==='messy')target=t.docStore==='consolidated'?this.optName('graphStore',t.graphStore)+' (multi-model)':'MongoDB Atlas';
      else target=this.optName('warehouse',t.warehouse)+' on '+this.optName('lakehouse',t.lakehouse);
      targetWhy=r.src==='paper'||r.quality==='messy'?'Document store handles OCR-d, irregular records with evolving schema.':'Lakehouse tables + warehouse give governed SQL analytics.';}
    mode=r.freshness==='stream'?'Live IoT \u2192 '+this.optName('streaming',t.streaming)+' \u2192 Flink':r.freshness==='cdc'?(t.ingestion==='airbyte'?'Debezium CDC':'Managed CDC'):r.src==='paper'?'Scheduled re-scan (OCR)':'Scheduled batch ELT';
    return{verdict,reason,target,targetWhy,mode,inPlace};
  }
  setRouter(k,v){this.set({router:{...this.state.router,[k]:v}});}

  /* ---------- notes ---------- */
  NOTES(){
    const t=this.state.tech;
    const noteList=[
      {id:'ontology',title:'Ontology model',keys:['graphStore','docStore'],body:()=>`Datasets become typed objects; natural-language relationships become typed links (feeds, consumed-by, same-entity, aggregated-into, references) with a join key, cardinality and a confidence score. The graph lives in ${this.optName('graphStore',t.graphStore)}${t.graphStore==='arango'?' as a consolidated multi-model store (objects, links and vectors together)':', with documents in '+(t.docStore==='mongo'?'MongoDB Atlas':'the graph store')}. Links are versioned so the ontology can evolve without losing lineage.`},
      {id:'storage',title:'Storage consolidation',keys:['warehouse','lakehouse','docStore','vectorStore','graphStore'],body:()=>`Relational/analytic data sits on ${this.optName('lakehouse',t.lakehouse)} queried by ${this.optName('warehouse',t.warehouse)}. ${t.warehouse==='databricks'?'Databricks subsumes the table catalog (Unity Catalog) and part of the lakehouse layer.':'A separate Open Catalog (Polaris) governs Iceberg metadata.'} ${t.docStore==='consolidated'?'Documents and vectors are folded into the multi-model graph store — fewer moving parts.':'Messy/doc data is in MongoDB Atlas'+(t.vectorStore==='standalone'?'; embeddings in a standalone vector store.':t.vectorStore==='mongoatlas'?'; embeddings via Atlas Vector Search.':'; embeddings in the graph index.')}`},
      {id:'provision',title:'Provisioning & tenancy',keys:['iac','runtime'],body:()=>`Each customer gets a dedicated single-tenant data plane, provisioned and torn down by the shared control plane using ${this.optName('iac',t.iac)}. ${t.iac==='crossplane'?'Resources are Kubernetes CRDs reconciled continuously — the control-plane runtime is therefore Kubernetes.':t.iac==='terraform'?'State is held in a remote backend with locking; the provisioner shells out via terraform-exec/CDKTF.':'IaC runs as a library driven directly by the onboarding agent.'} Control-plane runtime: ${this.optName('runtime',t.runtime)}.`},
      {id:'lineage',title:'Lineage & ops',keys:['pipelineOrch','ingestion'],body:()=>`${t.ingestion==='airbyte'?'Self-hosted Airbyte keeps data in-tenant and uses Debezium for log-based CDC.':this.optName('ingestion',t.ingestion)+' provides managed connectors and CDC — no ingestion infra to run.'} ${t.pipelineOrch==='dagster'?'Dagster gives asset-native lineage end-to-end.':this.optName('pipelineOrch',t.pipelineOrch)+' is task-centric, so OpenLineage/Marquez captures lineage.'} Every dataset and link is traceable source-to-insight.`},
      {id:'security',title:'Security & tenancy',keys:['auth','secrets'],body:()=>`Per-tenant isolation with least-privilege scoped credentials. Identity via ${this.optName('auth',t.auth)} (enterprise SSO + SCIM). Source and resource secrets in ${t.secrets==='vault'?'a self-hosted HashiCorp Vault with dynamic, leased secrets':'a managed cloud Secrets Manager'}. Encryption in transit and at rest; full audit logging; PII tagging carried on the ontology.`},
      {id:'cost',title:'Cost & right-sizing',keys:['streaming'],body:()=>`Traditional firms are often low-volume — default to simple scheduled batch. The streaming/IoT tier (${this.optName('streaming',t.streaming)} + Flink) is strictly opt-in, reserved for customers with real-time sensors or high event volume. ${t.streaming==='redpanda'?'Redpanda is ZooKeeper-free and BYOC, trimming streaming ops cost.':'Confluent is managed but premium — only switch it on when it earns its keep.'}`},
      {id:'phasing',title:'Phased plan & risks',keys:[],body:()=>`POC: cement + lamp anchors on mock data, two areas wired. Pilot: one real customer, FDE-led onboarding, 5\u201310 datasets, batch only. GA: multi-tenant control plane, opt-in streaming, SSO/SCIM, billing. Top risks: OCR quality on poor scans, relationship-authoring fidelity, and per-tenant cost at low volume.`},
      {id:'glossary',title:'Glossary',keys:[],body:()=>`Ontology \u2014 typed graph of datasets + relationships (the semantic layer). Control plane \u2014 multi-tenant orchestrator. Data plane \u2014 one customer\u2019s isolated stack. Storage router \u2014 decides connect-in-place vs ingest-and-store. GraphRAG \u2014 retrieval over graph paths for cited NL answers.`}
    ];
    return noteList;
  }

  /* ---------- nav ---------- */
  resetAll(){this.livePos={};this.set({tech:this.defaults(),positions:{},extraNodes:[],removedNodes:{},notes:{},router:{src:'paper',quality:'messy',volume:'low',freshness:'batch',residency:'none'},impact:null,selected:null});}

  saveNote(e){const id=e.target.dataset.note;this.set({notes:{...this.state.notes,[id]:e.target.innerText}});}

  /* ================= PRODUCT POC ================= */
  loadBiz(){
    if(window.MANJU_BIZ){this.biz=window.MANJU_BIZ;this.forceUpdate();return;}
    if((this._bizTries=(this._bizTries||0)+1)<40)setTimeout(()=>this.loadBiz(),80);
  }
  curKey(){return this.state.anchor;}
  curBiz(){
    if(!this.biz)return null;const b=this.biz[this.curKey()];if(!b)return null;
    const k=this.curKey();
    const removed=new Set((this.state.removedEdges[k]||[]).map(x=>x.a+'>'+x.b));
    const base=b.edges.filter(e=>!removed.has(e.a+'>'+e.b));
    const added=(this.state.addedEdges[k]||[]);
    return{...b,edges:[...base,...added]};
  }
  nodeById(b,id){return b.nodes.find(n=>n.id===id);}
  domColor(b,id){const n=this.nodeById(b,id);return n?(b.domains[n.domain]||'#7e8c98'):'#7e8c98';}
  /* ---- graph algorithms ---- */
  adjacency(b){const a={};b.nodes.forEach(n=>a[n.id]=new Set());b.edges.forEach(e=>{if(a[e.a]&&a[e.b]){a[e.a].add(e.b);a[e.b].add(e.a);}});return a;}
  betweenness(b){
    const A=this.adjacency(b);const ids=b.nodes.map(n=>n.id);const C={};ids.forEach(i=>C[i]=0);
    ids.forEach(s=>{
      const S=[],P={},sig={},d={};ids.forEach(t=>{P[t]=[];sig[t]=0;d[t]=-1;});
      sig[s]=1;d[s]=0;const Q=[s];
      while(Q.length){const v=Q.shift();S.push(v);A[v].forEach(w=>{if(d[w]<0){d[w]=d[v]+1;Q.push(w);}if(d[w]===d[v]+1){sig[w]+=sig[v];P[w].push(v);}});}
      const dl={};ids.forEach(t=>dl[t]=0);
      while(S.length){const w=S.pop();P[w].forEach(v=>{dl[v]+=(sig[v]/sig[w])*(1+dl[w]);});if(w!==s)C[w]+=dl[w];}
    });
    return C;
  }
  downstream(b,id){const out={};b.nodes.forEach(n=>out[n.id]=[]);b.edges.forEach(e=>{if(out[e.a])out[e.a].push(e.b);});
    const seen=new Set(),Q=[id];while(Q.length){const v=Q.shift();(out[v]||[]).forEach(w=>{if(!seen.has(w)&&w!==id){seen.add(w);Q.push(w);}});}return[...seen];}
  silos(b){
    const strong={};b.nodes.forEach(n=>strong[n.id]=0);
    b.edges.forEach(e=>{if(e.conf>=0.4){strong[e.a]++;strong[e.b]++;}});
    return b.nodes.filter(n=>strong[n.id]===0).map(n=>n.id);
  }
  /* ---- sphere layout ---- */
  buildSphere(b){
    const doms=Object.keys(b.domains);const dc={};
    doms.forEach((d,i)=>{const k=doms.length;const y=1-(i+0.5)/k*2;const r=Math.sqrt(1-y*y);const th=Math.PI*(3-Math.sqrt(5))*i;dc[d]={x:Math.cos(th)*r,y,z:Math.sin(th)*r};});
    const byDom={};b.nodes.forEach(n=>{(byDom[n.domain]=byDom[n.domain]||[]).push(n);});
    const pos={};let seed=42;const rnd=()=>{seed=(seed*1103515245+12345)&0x7fffffff;return seed/0x7fffffff;};
    Object.keys(byDom).forEach(d=>{const c=dc[d];byDom[d].forEach((n,i)=>{
      const sp=0.62;let x=c.x+(rnd()-0.5)*sp,y=c.y+(rnd()-0.5)*sp,z=c.z+(rnd()-0.5)*sp;
      const m=Math.hypot(x,y,z)||1;pos[n.id]={x:x/m,y:y/m,z:z/m};});});
    return pos;
  }
  recordScale(r){return Math.max(5,Math.min(16,4+Math.log10(Math.max(10,r))*1.7));}
  sphereCanvasRef(el){if(el){this._scanvas=el;this.wireSphere(el);}else{this._scanvas=null;}}
  ensureSphere(){const b=this.curBiz();if(!b)return null;const sig=this.curKey()+':'+b.edges.length+':'+b.nodes.length;
    if(this.sphere.sig!==sig){this.sphere.positions=this.buildSphere(b);this.sphere.sig=sig;}return b;}
  /* ---- free-rotation trackball matrix (no gimbal limit) ---- */
  rotX(a){const c=Math.cos(a),s=Math.sin(a);return[[1,0,0],[0,c,-s],[0,s,c]];}
  rotY(a){const c=Math.cos(a),s=Math.sin(a);return[[c,0,s],[0,1,0],[-s,0,c]];}
  mul3(a,b){const r=[[0,0,0],[0,0,0],[0,0,0]];for(let i=0;i<3;i++)for(let j=0;j<3;j++){let s=0;for(let k=0;k<3;k++)s+=a[i][k]*b[k][j];r[i][j]=s;}return r;}
  eulerR(x,y){return this.mul3(this.rotX(x),this.rotY(y));}
  /* re-orthonormalize R so accumulated float drift never skews the sphere */
  orthR(){const R=this.sphere.R;const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];const nm=v=>{const m=Math.hypot(v[0],v[1],v[2])||1;return[v[0]/m,v[1]/m,v[2]/m];};
    const r0=nm(R[0]);const d1=dot(R[1],r0);const r1=nm([R[1][0]-d1*r0[0],R[1][1]-d1*r0[1],R[1][2]-d1*r0[2]]);
    const r2=[r0[1]*r1[2]-r0[2]*r1[1],r0[2]*r1[0]-r0[0]*r1[2],r0[0]*r1[1]-r0[1]*r1[0]];this.sphere.R=[r0,r1,r2];}
  rotMat(){const R=this.sphere.R;return p=>({x:R[0][0]*p.x+R[0][1]*p.y+R[0][2]*p.z,y:R[1][0]*p.x+R[1][1]*p.y+R[1][2]*p.z,z:R[2][0]*p.x+R[2][1]*p.y+R[2][2]*p.z});}
  drawSphere(t){
    const el=this._scanvas;if(!el)return;const b=this.ensureSphere();if(!b)return;
    const dpr=Math.min(2,window.devicePixelRatio||1);const w=el.clientWidth,h=el.clientHeight;
    if(el.width!==Math.round(w*dpr)||el.height!==Math.round(h*dpr)){el.width=Math.round(w*dpr);el.height=Math.round(h*dpr);}
    const ctx=el.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    const dt=this.sphere.lastT?(t-this.sphere.lastT):16;this.sphere.lastT=t;
    if(this.state.autoRotate&&!this.sphere.drag){this.sphere.R=this.mul3(this.rotY(dt*0.00018),this.sphere.R);this.orthR();}
    const cx=w/2,cy=h/2,R=Math.min(w,h)*0.44*this.sphere.zoom;
    const rot=this.rotMat();const st=this.state;const hidden=st.hiddenDomains;
    // globe wireframe
    ctx.save();
    const radial=ctx.createRadialGradient(cx-R*0.25,cy-R*0.3,R*0.1,cx,cy,R*1.05);radial.addColorStop(0,'rgba(63,227,214,0.10)');radial.addColorStop(0.7,'rgba(40,80,90,0.04)');radial.addColorStop(1,'rgba(63,227,214,0)');ctx.fillStyle=radial;ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.fill();
    ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.strokeStyle='rgba(63,227,214,0.18)';ctx.lineWidth=1.2;ctx.stroke();
    const ring=(fn)=>{for(let half=0;half<2;half++){ctx.beginPath();let started=false;for(let i=0;i<=64;i++){const a=i/64*Math.PI*2;const p=rot(fn(a));const front=p.z>=0;if(front!==(half===0)){started=false;continue;}const x=cx+p.x*R,y=cy+p.y*R;if(!started){ctx.moveTo(x,y);started=true;}else ctx.lineTo(x,y);}ctx.strokeStyle=half===0?'rgba(130,160,180,0.16)':'rgba(130,160,180,0.05)';ctx.lineWidth=1;ctx.stroke();}};
    for(let k=-2;k<=2;k++){const lat=k/3;const r=Math.sqrt(1-lat*lat);ring(a=>({x:Math.cos(a)*r,y:lat,z:Math.sin(a)*r}));}
    for(let k=0;k<3;k++){const ph=k/3*Math.PI;ring(a=>({x:Math.cos(a)*Math.cos(ph),y:Math.sin(a),z:Math.cos(a)*Math.sin(ph)}));}
    ctx.restore();
    const q=(st.search||'').trim().toLowerCase();
    const proj={};b.nodes.forEach(n=>{const r=rot(this.sphere.positions[n.id]||{x:0,y:0,z:0});
      proj[n.id]={x:cx+r.x*R,y:cy+r.y*R,z:r.z,vis:!hidden[n.domain]};});
    this.sphere.screen=proj;
    const selN=st.selNode,hov=this.sphere.hover;const selL=st.selLink;
    const neigh=new Set();if(selN||hov){const f=selN||hov;b.edges.forEach(e=>{if(e.a===f)neigh.add(e.b);if(e.b===f)neigh.add(e.a);});}
    const focus=selN||hov;
    // edges
    const etype={feeds:'#3fe3d6',consumed_by:'#5aa6ff',same_entity:'#a78bfa',aggregated_into:'#e7b24d',references:'#7e8c98'};
    b.edges.forEach(e=>{const A=proj[e.a],B=proj[e.b];if(!A||!B||!A.vis||!B.vis)return;
      const depth=(A.z+B.z)/2;const da=0.32+0.5*((depth+1)/2);
      let col=etype[e.type]||'#7e8c98';let a=e.conf*da*0.55;let lw=1;
      const onFocus=focus&&(e.a===focus||e.b===focus);
      const isSel=selL&&selL.a===e.a&&selL.b===e.b;
      if(focus){if(onFocus){a=Math.min(0.95,e.conf*0.95);lw=1.8;}else{a*=0.12;}}
      if(isSel){a=1;lw=2.4;col='#7af0e6';}
      ctx.strokeStyle=this.rgba(col,a);ctx.lineWidth=lw;ctx.beginPath();ctx.moveTo(A.x,A.y);ctx.lineTo(B.x,B.y);ctx.stroke();});
    // nodes back-to-front
    const order=b.nodes.slice().filter(n=>proj[n.id].vis).sort((p,q2)=>proj[p.id].z-proj[q2.id].z);
    order.forEach(n=>{const P=proj[n.id];const depth=(P.z+1)/2;const rad=this.recordScale(n.records)*(0.55+0.45*depth)*this.sphere.zoom;
      const col=b.domains[n.domain]||'#7e8c98';
      const match=q&&(n.name.toLowerCase().includes(q)||n.domain.toLowerCase().includes(q));
      let alpha=0.45+0.55*depth;
      if(focus){if(n.id===focus||neigh.has(n.id))alpha=1;else alpha*=0.3;}
      if(q){alpha=match?1:alpha*0.25;}
      const isSel=n.id===selN;
      // glow
      ctx.beginPath();ctx.arc(P.x,P.y,rad,0,7);ctx.fillStyle=this.rgba(col,alpha);ctx.fill();
      ctx.lineWidth=1;ctx.strokeStyle=this.rgba('#06080a',0.6*alpha);ctx.stroke();
      if(isSel||n.id===hov||match){ctx.beginPath();ctx.arc(P.x,P.y,rad+3.5,0,7);ctx.strokeStyle=this.rgba(isSel?'#7af0e6':col,0.9);ctx.lineWidth=1.6;ctx.stroke();}
      // storage marker ring
      if(n.storage==='snowflake'){ctx.beginPath();ctx.arc(P.x,P.y,rad+1.5,0,7);ctx.strokeStyle=this.rgba('#3fe3d6',0.35*alpha);ctx.lineWidth=1;ctx.stroke();}
      const showLbl=isSel||n.id===hov||match||(rad>11&&depth>0.72);
      if(showLbl){ctx.font='600 11px IBM Plex Sans, sans-serif';ctx.textAlign='center';ctx.textBaseline='top';
        const tx=P.x,ty=P.y+rad+4;ctx.fillStyle=this.rgba('#0a0c0f',0.85*alpha);const tw=ctx.measureText(n.name).width;
        ctx.fillRect(tx-tw/2-4,ty-1,tw+8,15);ctx.fillStyle=this.rgba('#e6edf2',Math.min(1,alpha+0.2));ctx.fillText(n.name,tx,ty);}
    });
  }
  rgba(hex,a){const h=hex.replace('#','');const r=parseInt(h.slice(0,2),16),g=parseInt(h.slice(2,4),16),b=parseInt(h.slice(4,6),16);return`rgba(${r},${g},${b},${Math.max(0,Math.min(1,a))})`;}
  hitNode(mx,my){const pr=this.sphere.screen;let best=null,bd=1e9;const b=this.curBiz();if(!b)return null;
    b.nodes.forEach(n=>{const P=pr[n.id];if(!P||!P.vis)return;const rad=this.recordScale(n.records)*(0.55+0.45*(P.z+1)/2)*this.sphere.zoom+5;
      const d=Math.hypot(P.x-mx,P.y-my);if(d<rad&&d<bd&&P.z>-0.9){bd=d;best=n.id;}});return best;}
  hitLink(mx,my){const pr=this.sphere.screen;const b=this.curBiz();if(!b)return null;let best=null,bd=6;
    b.edges.forEach(e=>{const A=pr[e.a],B=pr[e.b];if(!A||!B||!A.vis||!B.vis)return;const d=this.segDist(mx,my,A.x,A.y,B.x,B.y);if(d<bd){bd=d;best=e;}});return best;}
  segDist(px,py,x1,y1,x2,y2){const dx=x2-x1,dy=y2-y1;const l2=dx*dx+dy*dy||1;let t=((px-x1)*dx+(py-y1)*dy)/l2;t=Math.max(0,Math.min(1,t));return Math.hypot(px-(x1+t*dx),py-(y1+t*dy));}
  wireSphere(el){if(el._wired)return;el._wired=true;
    const pt=ev=>{const r=el.getBoundingClientRect();return{x:ev.clientX-r.left,y:ev.clientY-r.top};};
    el.addEventListener('pointermove',ev=>{const p=pt(ev);if(this.sphere.drag){const d=this.sphere.drag;const dx=(p.x-d.x)*0.008,dy=(p.y-d.y)*0.008;this.sphere.R=this.mul3(this.mul3(this.rotX(-dy),this.rotY(dx)),this.sphere.R);this.orthR();this.sphere.drag={x:p.x,y:p.y,moved:d.moved+Math.abs(p.x-d.x)+Math.abs(p.y-d.y)};}else{const h=this.hitNode(p.x,p.y);if(h!==this.sphere.hover){this.sphere.hover=h;el.style.cursor=h?'pointer':'grab';}}});
    el.addEventListener('pointerdown',ev=>{const p=pt(ev);this.sphere.drag={x:p.x,y:p.y,moved:0,sx:p.x,sy:p.y};el.classList.add('grab');el.setPointerCapture&&el.setPointerCapture(ev.pointerId);});
    el.addEventListener('pointerup',ev=>{const d=this.sphere.drag;this.sphere.drag=null;el.classList.remove('grab');const p=pt(ev);
      if(d&&d.moved<5){const n=this.hitNode(p.x,p.y);if(n){this.selectN(n);}else{const l=this.hitLink(p.x,p.y);if(l)this.selectL(l);else this.clearSel();}}});
    el.addEventListener('pointerleave',()=>{this.sphere.hover=null;});
    el.addEventListener('wheel',ev=>{ev.preventDefault();this.sphere.zoom=Math.max(0.55,Math.min(2.4,this.sphere.zoom*(ev.deltaY<0?1.08:0.93)));},{passive:false});
  }
  selectN(id){this.set({selNode:id,selLink:null,ontoPane:'detail'});}
  selectL(e){this.set({selLink:e,selNode:null,ontoPane:'detail'});}
  clearSel(){if(this.state.selNode||this.state.selLink)this.set({selNode:null,selLink:null});}
  toggleRotate(){this.set({autoRotate:!this.state.autoRotate});}
  resetView(){this.sphere.R=this.eulerR(-0.25,0.5);this.sphere.zoom=1;this.set({});}
  onSearch(e){this.set({search:e.target.value});}
  toggleDomain(d){const h={...this.state.hiddenDomains};if(h[d])delete h[d];else h[d]=1;this.set({hiddenDomains:h});}
  /* ---- ask the ontology ---- */
  askPreset(qobj){this.set({askVal:qobj.q,answer:{q:qobj.q,thinking:true,txt:qobj.a,cites:qobj.cites}});
    clearTimeout(this._askT);this._askT=setTimeout(()=>{const a=this.state.answer;if(a)this.set({answer:{...a,thinking:false}});},850);}
  askFree(){const b=this.curBiz();if(!b)return;const q=(this.state.askVal||'').trim();if(!q)return;
    const ql=q.toLowerCase();const bz=this.biz[this.curKey()];
    let match=bz.questions.find(x=>{const w=x.q.toLowerCase().split(/\W+/).filter(s=>s.length>4);return w.some(s=>ql.includes(s));});
    if(!match){if(/silo|isolat|disconnect/.test(ql))match=bz.questions[2];else if(/break|impact|fail|blast|depend/.test(ql))match=bz.questions[1];else match=bz.questions[0];}
    this.set({answer:{q,thinking:true,txt:match.a,cites:match.cites}});
    clearTimeout(this._askT);this._askT=setTimeout(()=>{const a=this.state.answer;if(a)this.set({answer:{...a,thinking:false}});},850);}
  /* ---- describe relationships ---- */
  relMeta(){return[['feeds','feeds'],['consumed_by','is consumed by'],['same_entity','is the same entity as'],['aggregated_into','is aggregated into'],['references','references']];}
  addRelationship(){const b=this.curBiz();if(!b)return;const k=this.curKey();const s=this.state;
    const a=s.descA||b.nodes[0].id,bb=s.descB||b.nodes[1].id;if(a===bb)return;
    const edge={a,b:bb,type:s.descRel,key:s.descKey||'\u2014',card:s.descCard,conf:0.9,_new:true};
    this.set({addedEdges:{...s.addedEdges,[k]:[...(s.addedEdges[k]||[]),edge]},descKey:'',descNote:''});
    this._newEdge=a+'>'+bb;clearTimeout(this._neT);this._neT=setTimeout(()=>{this._newEdge=null;this.forceUpdate();},2600);}
  removeRel(edge){const k=this.curKey();const s=this.state;
    if(edge._new){this.set({addedEdges:{...s.addedEdges,[k]:(s.addedEdges[k]||[]).filter(e=>!(e.a===edge.a&&e.b===edge.b&&e.type===edge.type))}});}
    else{this.set({removedEdges:{...s.removedEdges,[k]:[...(s.removedEdges[k]||[]),{a:edge.a,b:edge.b}]}});}}
  /* ---- storage & ingestion ---- */
  storageReco(n){if(n.ingest==='ocr'||n.storage==='mongo')return['mongo','Ingest → Mongo'];
    if(n.storage==='inplace')return['inplace','Connect in place'];return['snowflake','Ingest → Snowflake'];}
  setStorage(id,v){const k=this.curKey();this.set({storageOv:{...this.state.storageOv,[k]:{...this.state.storageOv[k],[id]:v}}});}
  setIngest(id,v){const k=this.curKey();this.set({ingestOv:{...this.state.ingestOv,[k]:{...this.state.ingestOv[k],[id]:v}}});}
  /* ---- review ---- */
  editReview(i,e){this.set({reviewEdits:{...this.state.reviewEdits,[i]:e.target.value},reviewCommitted:false});}
  commitReview(){this.set({reviewCommitted:true});}
  /* ---- anchor + nav ---- */
  setAnchor(a){if(a===this.state.anchor)return;this.set({anchor:a,selNode:null,selLink:null,answer:null,askVal:'',search:'',ontoPane:'insights',reviewCommitted:false,reviewEdits:{},descA:null,descB:null});}

  productVals(){
    const s=this.state;const b=this.curBiz();const k=this.curKey();
    const bz=this.biz?this.biz[k]:null;
    const tab=s.prodTab;
    const base={
      tabSphere:'subtab'+(tab==='sphere'?' on':''),tabConnect:'subtab'+(tab==='connect'?' on':''),tabDescribe:'subtab'+(tab==='describe'?' on':''),tabStorage:'subtab'+(tab==='storage'?' on':''),
      goSphere:()=>this.set({prodTab:'sphere'}),goConnect:()=>this.set({prodTab:'connect'}),goDescribe:()=>this.set({prodTab:'describe'}),goStorageS:()=>this.set({prodTab:'storage'}),
      isSphere:tab==='sphere',isConnect:tab==='connect',isDescribe:tab==='describe',isStorageS:tab==='storage',
      anchorCement:'segbtn'+(k==='cement'?' on':''),anchorLamp:'segbtn'+(k==='lamp'?' on':''),
      setCement:()=>this.setAnchor('cement'),setLamp:()=>this.setAnchor('lamp'),
      anchorNameTxt:bz?bz.name:'Loading…',anchorTag:bz?bz.tagline:'',
      sphereCanvasRef:el=>this.sphereCanvasRef(el)
    };
    if(!b)return base;
    // sphere chrome
    base.legendDomains=Object.keys(b.domains).map(d=>({name:d,color:b.domains[d],cls:'legitem'+(s.hiddenDomains[d]?' off':''),toggle:()=>this.toggleDomain(d)}));
    base.rotCls='sbtn'+(s.autoRotate?' on':'');base.toggleRotate=()=>this.toggleRotate();base.resetView=()=>this.resetView();
    base.searchVal=s.search;base.onSearch=e=>this.onSearch(e);
    base.sphereStat=b.nodes.length+' datasets · '+b.edges.length+' links · drag to rotate · scroll to zoom';
    base.paneInsightsCls='opanseg'+(s.ontoPane==='insights'?' on':'');base.paneDetailCls='opanseg'+(s.ontoPane==='detail'?' on':'');
    base.showInsights=()=>this.set({ontoPane:'insights'});base.showDetail=()=>this.set({ontoPane:'detail'});
    base.showInsightsView=s.ontoPane==='insights';
    const detailMode=s.ontoPane==='detail';
    base.showNodeDetail=detailMode&&!!s.selNode;base.showLinkDetail=detailMode&&!!s.selLink&&!s.selNode;
    base.showEmptyDetail=detailMode&&!s.selNode&&!s.selLink;
    // insights
    const C=this.betweenness(b);let hub=b.nodes[0].id,hv=-1;Object.keys(C).forEach(id=>{if(C[id]>hv){hv=C[id];hub=id;}});
    const hubNode=this.nodeById(b,hub);
    base.hubName=hubNode.name;
    base.hubTxt=hubNode.name+' has the highest betweenness centrality — the most shortest-paths between datasets route through it, making it the structural bottleneck and the highest-leverage place to improve data quality.';
    base.hubCites=[hub,...this.adjList(b,hub).slice(0,3)].map(id=>({name:this.nodeById(b,id).name,pick:()=>this.selectN(id)}));
    const sel=s.selNode;
    base.blastHasSel=!!sel;base.blastNoSel=!sel;
    if(sel){const ds=this.downstream(b,sel);base.blastName=this.nodeById(b,sel).name;base.blastCount=ds.length;
      base.blastNodes=ds.map(id=>({name:this.nodeById(b,id).name,pick:()=>this.selectN(id)}));}
    else{base.blastNodes=[];}
    const silo=this.silos(b);const weak=this.weaklyLinked(b);const siloIds=silo.length?silo:weak;
    base.siloTxt=siloIds.length?(siloIds.map(id=>this.nodeById(b,id).name).join(', ')+' '+(siloIds.length>1?'are':'is')+' barely connected to the rest of the ontology — only low-confidence links, so they cannot yet be correlated with operations where they would add value.'):'No isolated datasets — the ontology is fully connected.';
    base.siloCites=siloIds.map(id=>({name:this.nodeById(b,id).name,pick:()=>this.selectN(id)}));
    base.anomTitle=b.anomaly.title;base.anomText=b.anomaly.text;
    base.anomPath=b.anomaly.path.map((id,i)=>({name:this.nodeById(b,id).name,arr:i<b.anomaly.path.length-1?'→':'',pick:()=>this.selectN(id)}));
    base.presetQs=bz.questions.map(q=>({q:q.q,pick:()=>this.askPreset(q)}));
    base.askVal=s.askVal;base.onAsk=e=>this.set({askVal:e.target.value});base.askKey=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();this.askFree();}};
    const ans=s.answer;base.answerShow=!!ans;base.answerThinking=ans&&ans.thinking;base.answerReady=ans&&!ans.thinking;
    base.answerTxt=ans?ans.txt:'';base.answerCites=ans?ans.cites.map(id=>({name:this.nodeById(b,id)?this.nodeById(b,id).name:id,pick:()=>this.selectN(id)})):[];
    // node detail
    if(s.selNode){const n=this.nodeById(b,s.selNode);if(n){
      const storeMap={inplace:['Connect-in-place','#5aa6ff','◈'],mongo:['MongoDB (doc)','#3fd99b','❏'],snowflake:['Snowflake+Iceberg','#3fe3d6','❄']};
      const ingMap={ocr:'OCR scan',manual:'Manual',filedrop:'File drop',cdc:'DB CDC',batch:'Batch ELT',iot:'IoT stream'};
      const st=storeMap[n.storage]||['—','#7e8c98','◌'];
      base.ndName=n.name;base.ndDomain=n.domain;base.ndColor=b.domains[n.domain];
      base.ndStore=st[0];base.ndStoreColor=st[1];base.ndStoreIcon=st[2];
      base.ndIngest=ingMap[n.ingest]||n.ingest;base.ndFresh=n.fresh;base.ndRecords=n.records>=1000000?(n.records/1e6).toFixed(1)+'M':n.records>=1000?(n.records/1e3).toFixed(0)+'k':n.records;
      base.ndDesc=n.desc;base.ndSchema=n.columns.map(c=>({name:c[0],type:c[1]}));
      base.ndRows=n.rows.map(r=>({cells:r}));
      const up=b.edges.filter(e=>e.b===n.id).map(e=>({name:this.nodeById(b,e.a).name,type:this.relLabel(e.type),color:this.domColor(b,e.a),pick:()=>this.selectN(e.a)}));
      const down=b.edges.filter(e=>e.a===n.id).map(e=>({name:this.nodeById(b,e.b).name,type:this.relLabel(e.type),color:this.domColor(b,e.b),pick:()=>this.selectN(e.b)}));
      base.ndUpstream=up;base.ndDownstream=down;base.ndHasUp=up.length>0;base.ndHasDown=down.length>0;
    }}
    if(s.selLink){const e=s.selLink;base.ldFrom=this.nodeById(b,e.a).name;base.ldTo=this.nodeById(b,e.b).name;base.ldType=this.relLabel(e.type);base.ldKey=e.key;base.ldCard=e.card;base.ldConf=e.conf.toFixed(2);}
    // connect screen
    const ocrNode=this.nodeById(b,k==='cement'?'kiln':'packaging');
    base.ocrDocName=ocrNode.name;
    base.ocrJson=this.ocrJsonFor(k);base.ocrSchema=this.ocrSchemaFor(ocrNode);
    base.reviewRows=this.reviewRowsFor(ocrNode);base.reviewCommitted=s.reviewCommitted;base.commitReview=()=>this.commitReview();
    // describe screen
    base.dsOptions=b.nodes.map(n=>({id:n.id,name:n.name}));
    base.relOptions=this.relMeta().map(r=>({id:r[0],label:r[1]}));
    base.descA=s.descA||b.nodes[0].id;base.descRel=s.descRel;base.descB=s.descB||b.nodes[1].id;base.descKey=s.descKey;base.descCard=s.descCard;base.descNote=s.descNote;
    base.setDescA=e=>this.set({descA:e.target.value});base.setDescRel=e=>this.set({descRel:e.target.value});base.setDescB=e=>this.set({descB:e.target.value});
    base.setDescKey=e=>this.set({descKey:e.target.value});base.setDescCard=e=>this.set({descCard:e.target.value});base.setDescNote=e=>this.set({descNote:e.target.value});
    base.addRelationship=()=>this.addRelationship();
    base.relCount=b.edges.length;
    base.relList=b.edges.map(e=>({text:this.nodeById(b,e.a).name+' → '+this.nodeById(b,e.b).name,type:this.relLabel(e.type),color:this.domColor(b,e.a),cls:'relitem'+((this._newEdge===e.a+'>'+e.b)?' new':''),removable:true,remove:()=>this.removeRel(e)}));
    // storage screen
    base.storageRows=b.nodes.map(n=>{const stor=(s.storageOv[k]&&s.storageOv[k][n.id])||n.storage;const ing=(s.ingestOv[k]&&s.ingestOv[k][n.id])||n.ingest;const reco=this.storageReco(n);
      return{name:n.name,domain:n.domain,color:b.domains[n.domain],records:n.records>=1000000?(n.records/1e6).toFixed(1)+'M':n.records>=1000?(n.records/1e3).toFixed(0)+'k':String(n.records),
        reco:reco[1],recoCls:reco[0],storage:stor,ingest:ing,setStorage:e=>this.setStorage(n.id,e.target.value),setIngest:e=>this.setIngest(n.id,e.target.value)};});
    return base;
  }
  adjList(b,id){const out=[];b.edges.forEach(e=>{if(e.a===id)out.push(e.b);if(e.b===id)out.push(e.a);});return[...new Set(out)];}
  weaklyLinked(b){const strong={};b.nodes.forEach(n=>strong[n.id]=0);b.edges.forEach(e=>{if(e.conf>=0.4){strong[e.a]++;strong[e.b]++;}});
    return b.nodes.filter(n=>strong[n.id]===0).map(n=>n.id);}
  relLabel(t){return({feeds:'feeds',consumed_by:'consumed by',same_entity:'same entity',aggregated_into:'aggregated into',references:'references'})[t]||t;}
  ocrJsonFor(k){if(k==='cement')return'{\n  "doc_type": "kiln_shift_log",\n  "kiln_id": "KILN-2",\n  "date": "2026-06-21",\n  "entries": [\n    { "batch": "CLK-2606-118", "temp": "1448",\n      "fuel_rate": "8.2", "operator": "R. Okonkwo",\n      "downtime": "35 min" }\n  ],\n  "confidence": 0.91\n}';
    return'{\n  "doc_type": "packaging_tally",\n  "line_id": "PK-1",\n  "date": "2026-06-21",\n  "entries": [\n    { "product": "LMP-PEND-24W", "cartons": "200",\n      "units": "2400", "rejects": "12",\n      "operator": "D. Russo" }\n  ],\n  "confidence": 0.88\n}';}
  ocrSchemaFor(n){return n.columns.map(c=>'  '+c[0]+': '+c[1]).join('\n');}
  reviewRowsFor(n){const ed=this.state.reviewEdits;const r=n.rows[0];return n.columns.slice(0,6).map((c,i)=>({field:c[0],value:ed[i]!=null?ed[i]:String(r[i]),type:c[1],tag:(i===3?'CHECK':'OK'),tagCls:(i===3?'fix':'ok'),edit:e=>this.editReview(i,e)}));}

  /* ---------- render ---------- */
  renderVals(){
    const s=this.state,t=s.tech,res=this.resolve(t),c=res.c;
    const adjKeys={};res.adj.forEach(a=>adjKeys[a[0]]=a);
    const stream=s.showStreaming;
    const gnodes=this.graphNodes(c,stream);
    const lbl=s._lbl||{};
    const planeName={control:'Control plane',data:'Per-customer data plane',external:'External service'};
    const nodes=gnodes.map(n=>{
      const dim=s.plane!=='both'&&n.pl!==s.plane&&n.g!=='external';
      const cls='anode g-'+n.g+(s.selected===n.id?' sel':'')+(s.flash[n.id]?' flash':'')+(dim?' dim':'');
      const iconKey=n.tech?c[n.tech]:n.id;
      return{id:n.id,label:lbl[n.id]||n.label,sub:n.sub,what:n.what||'',group:n.g,layer:n.layer||'',tech:n.tech?this.optName(n.tech,c[n.tech]):(n.extra?'custom':''),iconKey,cls};
    });
    const zones=this.LAYERS().map(l=>({id:l.id,name:l.name,color:l.color}));
    const edges=this.EDGE_DEFS().filter(e=>!e.cond||e.cond(c)).filter(e=>{
      const ids=new Set(gnodes.map(n=>n.id));return ids.has(e.f)&&ids.has(e.t)&&(e.tier!=='stream'||stream);
    }).map(e=>{
      const k=e.k||'';const hot=s.flash[e.f]||s.flash[e.t];
      const dimF=s.plane!=='both';
      let cls='aedge'+(k?' '+k:'')+(e.tier==='stream'?' stream':'')+(hot?' hot':'');
      return{id:e.f+'__'+e.t,cls,marker:hot?'url(#arrowhot)':'url(#arrow)'};
    });
    const selDef=[...this.NODE_DEFS(),...(s.extraNodes||[])].find(x=>x.id===s.selected);
    let selected=null;
    if(selDef){
      const hasTech=!!selDef.tech;
      const dOpt=hasTech?this.DECISIONS().find(d=>d.id===selDef.tech):null;
      const cur=hasTech?c[selDef.tech]:null;
      const curOpt=dOpt?dOpt.options.find(o=>o.id===cur):null;
      const runner=dOpt?dOpt.options.find(o=>o.id!==cur):null;
      selected={id:selDef.id,label:lbl[selDef.id]||this.nodeLabel(selDef,c),sub:selDef.sub,group:selDef.g,what:selDef.what,
        iconKey:selDef.tech?c[selDef.tech]:selDef.id,
        hasTech,techName:curOpt?curOpt.name:'',why:curOpt?curOpt.rat:'',runnerUp:runner?runner.name+' — '+runner.rat:'',
        planeName:planeName[selDef.pl]||'\u2014',deletable:true};
    }
    const decisions=this.DECISIONS().map(d=>{
      const cur=c[d.id],raw=t[d.id];const auto=adjKeys[d.id];
      const changed=s.impact&&(s.impact.dec===d.id||(s.impact.deps||[]).some(x=>x.txt.indexOf(d.title)===0));
      return{id:d.id,layer:d.layer,title:d.title,locked:false,unlocked:true,
        cls:'dcard'+(changed?' changed':''),
        options:d.options.map(o=>({id:o.id,name:o.name,rat:o.rat,trade:o.trade,
          isDefault:o.id===d.def,isAuto:auto&&auto[0]&&o.id===cur&&cur!==raw,
          cls:'opt'+(o.id===cur?' sel':'')+(auto&&o.id===cur&&cur!==raw?' auto':''),
          pick:()=>this.pickOption(d.id,o.id)}))};
    });
    const locked=this.LOCKED().map(l=>({id:l.id,layer:l.layer,title:l.title,locked:true,unlocked:false,cls:'dcard locked',lockedName:l.name,lockedWhy:l.why,options:[]}));
    const allDecisions=[...decisions,...locked];

    const pillars=this.PILLARS().map(p=>({id:p.id,ix:p.ix,name:p.name,cls:'pillbtn'+(p.id===s.flowPillar?' on':''),pick:()=>this.pickPillar(p.id)}));
    const cp=this.curPillar();
    const flowSteps=cp.steps.map((st,i)=>({n:i+1,name:st.name,desc:st.desc,tech:st.tech,
      cls:'fstep'+(i<s.flowStep?' done':i===s.flowStep?' active':' pending')}));
    const playLabel=s.flowPlaying?'❚❚ Pause':'▶ Play';
    const flowCap=s.flowStep>=cp.steps.length?'Sequence complete':'Step '+Math.min(s.flowStep+1,cp.steps.length)+' of '+cp.steps.length;

    const routerInputs=this.routerCfg().map(r=>({id:r.id,label:r.label,options:r.options.map(o=>({label:o[1],cls:'rchip'+(s.router[r.id]===o[0]?' on':''),pick:()=>this.setRouter(r.id,o[0])}))}));
    const rr=this.routerResult();

    const notes=this.NOTES().map(n=>{
      const hot=s.impact&&(s.impact.notes||[]).includes(n.title);
      const body=s.notes[n.id]!=null?s.notes[n.id]:n.body();
      return{id:n.id,title:n.title,body,cls:'notecard'+(hot?' hot':''),meta:n.keys.length?'auto-updates with: '+n.keys.join(', '):'editable'};
    });

    const hasImpact=!!s.impact;
    const impact=s.impact?{...s.impact,fromA:s.impact.from.a,fromB:s.impact.from.b,
      hasChanges:s.impact.changes.length>0,hasDeps:s.impact.deps.length>0,hasNotes:s.impact.notes.length>0}:null;

    return{
      sysCls:'areabtn'+(s.area==='system'?' on':''),prodCls:'areabtn'+(s.area==='product'?' on':''),
      isSystem:s.area==='system',isProduct:s.area==='product',
      goSystem:()=>this.set({area:'system'}),goProduct:()=>this.set({area:'product'}),resetAll:()=>this.resetAll(),
      tabArch:'subtab'+(s.sysTab==='architecture'?' on':''),tabBoard:'subtab'+(s.sysTab==='techboard'?' on':''),
      tabFlows:'subtab'+(s.sysTab==='flows'?' on':''),tabRouter:'subtab'+(s.sysTab==='router'?' on':''),tabNotes:'subtab'+(s.sysTab==='notes'?' on':''),
      goArch:()=>this.set({sysTab:'architecture',selected:null}),goBoard:()=>this.set({sysTab:'techboard'}),goFlows:()=>this.set({sysTab:'flows'}),goRouter:()=>this.set({sysTab:'router'}),goNotes:()=>this.set({sysTab:'notes'}),
      isArch:s.sysTab==='architecture',isBoard:s.sysTab==='techboard',isFlows:s.sysTab==='flows',isRouter:s.sysTab==='router',isNotes:s.sysTab==='notes',
      planeBoth:'segbtn'+(s.plane==='both'?' on':''),planeControl:'segbtn'+(s.plane==='control'?' on':''),planeData:'segbtn'+(s.plane==='data'?' on':''),
      setPlaneBoth:()=>this.set({plane:'both'}),setPlaneControl:()=>this.set({plane:'control'}),setPlaneData:()=>this.set({plane:'data'}),
      streamCls:'toggle'+(s.showStreaming?' on':''),toggleStream:()=>this.set({showStreaming:!s.showStreaming}),
      addNode:()=>this.addNode(),autoLayout:()=>this.autoLayout(),
      canvasRef:el=>{this._canvas=el;if(el)this._wire();},worldRef:el=>this._world=el,edgesRef:el=>this._edges=el,
      zoomIn:()=>this.zoomBy(1.15),zoomOut:()=>this.zoomBy(0.87),zoomFit:()=>this.zoomFit(),
      nodes,edges,zones,selectedNode:selected,closeNode:()=>this.closeNode(),editLabel:e=>this.editLabel(e),deleteNode:()=>this.deleteNode(),
      decisions:allDecisions,resetTech:()=>this.set({tech:this.defaults(),impact:null}),
      impact,hasImpact,closeImpact:()=>this.set({impact:null}),
      pillars,flowSteps,playLabel,flowCap,flowPlay:()=>this.flowPlay(),flowStep:()=>this.flowStepFn(),flowReset:()=>this.flowReset(),
      routerInputs,routVerdict:rr.verdict,routVerdictCls:'routverdict '+(rr.inPlace?'place':'store'),routReason:rr.reason,routTarget:rr.target,routTargetWhy:rr.targetWhy,routMode:rr.mode,
      notes,saveNote:e=>this.saveNote(e),
      ...this.productVals()
    };
  }

  componentWillUnmount(){
    cancelAnimationFrame(this._raf);clearInterval(this._flowT);
    clearTimeout(this._flashT);clearTimeout(this._askT);clearTimeout(this._neT);
    if(this._winWired){window.removeEventListener('pointermove',this._onMove);window.removeEventListener('pointerup',this._onUp);}
  }

  render(){
    const v = this.renderVals();
    const kStyle = {font:"600 10px 'IBM Plex Mono'",letterSpacing:'.1em',textTransform:'uppercase',color:'var(--txt3)',marginBottom:'7px'};
    return (
      <div className="app">
        <div className="topbar">
          <div className="brand">
            <div className="logo">
              <svg viewBox="0 0 22 22" width="22" height="22">
                <circle cx="11" cy="11" r="9" fill="none" stroke="#3fe3d6" strokeWidth="1.2" opacity=".5"/>
                <circle cx="11" cy="11" r="3.2" fill="#3fe3d6"/>
                <circle cx="11" cy="2.5" r="1.6" fill="#7af0e6"/>
                <circle cx="18.5" cy="15" r="1.6" fill="#a78bfa"/>
                <circle cx="4" cy="15.5" r="1.6" fill="#e7b24d"/>
                <line x1="11" y1="11" x2="11" y2="2.5" stroke="#3fe3d6" strokeWidth="1" opacity=".4"/>
                <line x1="11" y1="11" x2="18.5" y2="15" stroke="#3fe3d6" strokeWidth="1" opacity=".4"/>
                <line x1="11" y1="11" x2="4" y2="15.5" stroke="#3fe3d6" strokeWidth="1" opacity=".4"/>
              </svg>
            </div>
            <div><div className="brandname">Manju</div><div className="brandsub">Data Ontology Platform</div></div>
          </div>
          <div className="areanav">
            <button className={v.sysCls} onClick={v.goSystem}><span className="dot"></span>System Design</button>
            <button className={v.prodCls} onClick={v.goProduct}><span className="dot"></span>Product POC</button>
          </div>
          <div className="spacer"></div>
          <div className="envtag">INTERNAL · POC · v0.1</div>
          <button className="tbtn warn" onClick={v.resetAll}>↺ Reset to defaults</button>
        </div>

        <div className="areawrap">
          {v.isSystem && (
            <div className="sysarea">
              <div className="subnav">
                <button className={v.tabArch} onClick={v.goArch}><span className="ix">A1</span>Architecture Explorer</button>
                <button className={v.tabBoard} onClick={v.goBoard}><span className="ix">A3</span>Tech-Choice Board</button>
                <button className={v.tabFlows} onClick={v.goFlows}><span className="ix">A2</span>Data Flows</button>
                <button className={v.tabRouter} onClick={v.goRouter}><span className="ix">A4</span>Storage Router</button>
                <button className={v.tabNotes} onClick={v.goNotes}><span className="ix">A5</span>Design Notes</button>
              </div>
              <div className="panebody">

                {v.isArch && (<>
                  <div className="archtop">
                    <span className="lbl">View</span>
                    <div className="seg">
                      <button className={v.planeBoth} onClick={v.setPlaneBoth}>Full system</button>
                      <button className={v.planeControl} onClick={v.setPlaneControl}>Control plane</button>
                      <button className={v.planeData} onClick={v.setPlaneData}>Data plane</button>
                    </div>
                    <div className={v.streamCls} onClick={v.toggleStream}><div className="switch"></div>Streaming / IoT tier</div>
                    <div className="spacer"></div>
                    <button className="tbtn" onClick={v.addNode}>+ Add node</button>
                    <button className="tbtn" onClick={v.autoLayout}>⊞ Auto-layout</button>
                  </div>
                  <div className="canvas" ref={v.canvasRef}>
                    <div className="gridbg"></div>
                    <div className="world" ref={v.worldRef}>
                      {v.zones.map(z=>(
                        <div key={z.id} className="zonebox" data-zone={z.id} style={{'--zone':z.color}}>
                          <div className="zonelabel">{z.name}</div>
                        </div>
                      ))}
                      <svg className="aedges" ref={v.edgesRef}>
                        <defs>
                          <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="rgba(150,170,190,.5)"/></marker>
                          <marker id="arrowhot" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="#3fe3d6"/></marker>
                        </defs>
                        {v.edges.map(e=>(<path key={e.id} className={e.cls} data-edge={e.id} markerEnd={e.marker}/>))}
                      </svg>
                      {v.nodes.map(n=>(
                        <div key={n.id} className={n.cls} data-id={n.id} data-layer={n.layer}>
                          <div className="nicon"><NodeIcon iconKey={n.iconKey}/></div>
                          <div className="nbody">
                            <span className="ngrp">{n.group}</span>
                            <div className="nname">{n.label}</div>
                            {n.sub && <div className="nsub">{n.sub}</div>}
                            {n.what && <div className="ndesc">{n.what}</div>}
                            {n.tech && <div className="ntech">{n.tech}</div>}
                          </div>
                        </div>
                      ))}
                    </div>
                    <div className="hint"><span><b>drag</b> node · <b>scroll</b> zoom · <b>drag bg</b> pan · <b>click</b> details</span></div>
                    <div className="zoomctl">
                      <button className="zbtn" onClick={v.zoomIn}>+</button>
                      <button className="zbtn" onClick={v.zoomOut}>−</button>
                      <button className="zbtn" onClick={v.zoomFit}>⊡</button>
                    </div>
                    {v.selectedNode && (
                      <div className="detail">
                        <button className="dclose" onClick={v.closeNode}>✕</button>
                        <div className="dhead">
                          <div className="dheadtop"><div className={"nicon g-"+v.selectedNode.group}><NodeIcon iconKey={v.selectedNode.iconKey} size={24}/></div><div className="pill" style={{'--accent':'#7e8c98'}}>{v.selectedNode.group}</div></div>
                          <input className="dinput" value={v.selectedNode.label} onChange={v.editLabel} style={{marginTop:'11px'}}/>
                        </div>
                        <div className="dbody">
                          <div className="field"><div className="k">Role</div><div className="v">{v.selectedNode.sub}</div></div>
                          <div className="field"><div className="k">What it is</div><div className="v">{v.selectedNode.what}</div></div>
                          {v.selectedNode.hasTech && (<>
                            <div className="field"><div className="k">Chosen technology</div><div className="v mono">{v.selectedNode.techName}</div></div>
                            <div className="field"><div className="k">Why this pick</div><div className="v">{v.selectedNode.why}</div></div>
                            <div className="field"><div className="k">Runner-up</div><div className="runnerup">{v.selectedNode.runnerUp}</div></div>
                          </>)}
                          <div className="field"><div className="k">Plane</div><div className="v mono">{v.selectedNode.planeName}</div></div>
                          {v.selectedNode.deletable && (<button className="delbtn" onClick={v.deleteNode}>Remove node from diagram</button>)}
                        </div>
                      </div>
                    )}
                  </div>
                </>)}

                {v.isBoard && (<>
                  <div className="boardwrap">
                    <div className="boardhead">
                      <div><div className="btitle">Tech-Choice Board</div><div className="bsub">Every layer exposes curated, business-feasible options. Swapping a choice propagates downstream — the architecture diagram, dependent choices, and design notes all react. Defaults follow the locked architecture in §4.</div></div>
                      <button className="tbtn warn" onClick={v.resetTech}>↺ Reset choices</button>
                    </div>
                    <div className="bgrid">
                      {v.decisions.map(d=>(
                        <div key={d.id} className={d.cls}>
                          <div className="dctop">
                            <div><div className="dlayer">{d.layer}</div><div className="dctitle">{d.title}</div></div>
                            {d.locked && (<div className="pill" style={{'--accent':'#7e8c98'}}>🔒 Locked</div>)}
                          </div>
                          {d.locked && (<div className="lockrow"><div className="optmain"><div className="optname">{d.lockedName}</div><div className="optrat">{d.lockedWhy}</div></div></div>)}
                          {d.unlocked && (
                            <div className="optrow">
                              {d.options.map(o=>(
                                <div key={o.id} className={o.cls} onClick={o.pick}>
                                  <div className="optradio"></div>
                                  <div className="optmain">
                                    <div className="optname">{o.name}{o.isDefault && (<span className="def">DEFAULT</span>)}{o.isAuto && (<span className="au">AUTO</span>)}</div>
                                    <div className="optrat">{o.rat}</div>
                                    <div className="opttrade">{o.trade}</div>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                  {v.hasImpact && (
                    <div className="impact">
                      <div className="imphead"><span className="ndot" style={{'--accent':'#3fe3d6',background:'#3fe3d6'}}></span><span className="impttl">Impact preview · {v.impact.title}</span><button className="impx" onClick={v.closeImpact}>✕</button></div>
                      <div className="impbody">
                        <div className="impfrom"><span className="a">{v.impact.fromA}</span> → <span className="b">{v.impact.fromB}</span></div>
                        {v.impact.hasChanges && (<><div className="impsec">Diagram changes</div>{v.impact.changes.map((ch,i)=>(<div key={i} className={"chg "+ch.t}><span className="s">{ch.s}</span><span>{ch.txt}</span></div>))}</>)}
                        {v.impact.hasDeps && (<><div className="impsec">Dependent choices</div>{v.impact.deps.map((dp,i)=>(<div key={i} className={"chg "+dp.t}><span className="s">{dp.s}</span><span>{dp.txt}</span></div>))}</>)}
                        {v.impact.hasNotes && (<><div className="impsec">Affected design notes</div><div>{v.impact.notes.map((nn,i)=>(<span key={i} className="notetag">{nn}</span>))}</div></>)}
                      </div>
                    </div>
                  )}
                </>)}

                {v.isFlows && (
                  <div className="flowwrap">
                    <div className="flowtop">{v.pillars.map(p=>(<button key={p.id} className={p.cls} onClick={p.pick}><div className="pillix">{p.ix}</div><div className="pillnm">{p.name}</div></button>))}</div>
                    <div className="flowstage"><div className="flowline">{v.flowSteps.map((s,i)=>(<div key={i} className={s.cls}><div className="fbox"><div className="fbn">{s.n}</div><div className="fname">{s.name}</div><div className="fdesc">{s.desc}</div><div className="ftech">{s.tech}</div></div><div className="fconn"></div></div>))}</div></div>
                    <div className="flowctl"><button className="stepbtn" onClick={v.flowReset}>↺ Reset</button><button className="playbtn" onClick={v.flowPlay}>{v.playLabel}</button><button className="stepbtn" onClick={v.flowStep}>Step →</button><span className="flowcap">{v.flowCap}</span></div>
                  </div>
                )}

                {v.isRouter && (
                  <div className="routwrap">
                    <div className="boardhead" style={{maxWidth:'1080px'}}><div><div className="btitle">Storage Router</div><div className="bsub">The LLM-plus-rules router decides, per dataset, whether to connect in place or ingest and store — and which target store. Tune the inputs to watch the recommendation change.</div></div></div>
                    <div className="routgrid">
                      <div className="routcard">{v.routerInputs.map(ri=>(<div key={ri.id} className="rinput"><div className="k">{ri.label}</div><div className="rchips">{ri.options.map((ro,i)=>(<button key={i} className={ro.cls} onClick={ro.pick}>{ro.label}</button>))}</div></div>))}</div>
                      <div className="routout">
                        <div className="lbl">Recommendation</div>
                        <div className={v.routVerdictCls}>{v.routVerdict}</div>
                        <div className="routreason">{v.routReason}</div>
                        <div className="routtarget"><div className="k" style={kStyle}>Target store</div><div className="bigval">{v.routTarget}</div><div className="routreason" style={{marginTop:'8px'}}>{v.routTargetWhy}</div></div>
                        <div className="routtarget"><div className="k" style={kStyle}>Ingestion mode</div><div className="bigval">{v.routMode}</div></div>
                      </div>
                    </div>
                  </div>
                )}

                {v.isNotes && (
                  <div className="noteswrap">
                    <div className="boardhead" style={{maxWidth:'1200px'}}><div><div className="btitle">Design Notes</div><div className="bsub">Editable architecture notes — click any block to edit. Several update automatically as you change tech choices. Persisted locally for the demo.</div></div></div>
                    <div className="notesgrid">{v.notes.map(nt=>(<div key={nt.id} className={nt.cls}><div className="notehd"><span className="ndot" style={{'--accent':'#3fe3d6',background:'#3fe3d6'}}></span><span className="notettl">{nt.title}</span></div><div className="noteedit" contentEditable suppressContentEditableWarning data-note={nt.id} onBlur={v.saveNote}>{nt.body}</div><div className="notemeta">{nt.meta}</div></div>))}</div>
                  </div>
                )}

              </div>
            </div>
          )}

          {v.isProduct && (
            <div className="prodarea">
              <div className="subnav">
                <button className={v.tabSphere} onClick={v.goSphere}><span className="ix">B1</span>Ontology Sphere</button>
                <button className={v.tabConnect} onClick={v.goConnect}><span className="ix">B3</span>Connect Data</button>
                <button className={v.tabDescribe} onClick={v.goDescribe}><span className="ix">B2</span>Describe Relationships</button>
                <button className={v.tabStorage} onClick={v.goStorageS}><span className="ix">B3</span>Storage &amp; Ingestion</button>
                <div className="anchortop">
                  <div className="anchorname"><div className="nm">{v.anchorNameTxt}</div><div className="tg">{v.anchorTag}</div></div>
                  <div className="anchorseg"><button className={v.anchorCement} onClick={v.setCement}>🏭 Cement</button><button className={v.anchorLamp} onClick={v.setLamp}>💡 Lamp</button></div>
                </div>
              </div>
              <div className="panebody">

                {v.isSphere && (
                  <div className="onto">
                    <div className="spherewrap">
                      <canvas className="spherecanvas" ref={v.sphereCanvasRef}></canvas>
                      <div className="spheretop">
                        <div className="searchbox"><span style={{color:'var(--txt3)',fontSize:'12px'}}>⌕</span><input placeholder="Search datasets…" value={v.searchVal} onChange={v.onSearch}/></div>
                        <div className="legend">{v.legendDomains.map((dm,i)=>(<div key={i} className={dm.cls} onClick={dm.toggle}><span className="legdot" style={{color:dm.color,background:dm.color}}></span>{dm.name}</div>))}</div>
                      </div>
                      <div className="spherebtns"><button className={v.rotCls} onClick={v.toggleRotate}>⟳ Auto-rotate</button><button className="sbtn" onClick={v.resetView}>⊡ Reset view</button></div>
                      <div className="spherestat">{v.sphereStat}</div>
                    </div>
                    <div className="ontopanel">
                      <div className="opanelhd"><button className={v.paneInsightsCls} onClick={v.showInsights}>Insights</button><button className={v.paneDetailCls} onClick={v.showDetail}>Detail</button></div>
                      <div className="opanbody">

                        {v.showInsightsView && (<>
                          <div className="insi hub">
                            <div className="insihd"><span className="insibadge b1">Bottleneck</span><span className="insititle">Highest-leverage hub</span></div>
                            <div className="insival">{v.hubName}</div>
                            <div className="insitxt">{v.hubTxt}</div>
                            <div className="cites">{v.hubCites.map((c,i)=>(<span key={i} className="cite" onClick={c.pick}>{c.name}</span>))}</div>
                          </div>
                          <div className="insi">
                            <div className="insihd"><span className="insibadge b4">Blast radius</span><span className="insititle">Impact / dependency</span></div>
                            {v.blastHasSel && (<><div className="insitxt">If <b style={{color:'var(--txt)'}}>{v.blastName}</b> degrades, <b style={{color:'var(--blue)'}}>{v.blastCount}</b> downstream datasets are impacted:</div><div className="pathrow">{v.blastNodes.map((bn,i)=>(<span key={i} className="pathnode" onClick={bn.pick}>{bn.name}</span>))}</div></>)}
                            {v.blastNoSel && (<div className="blastpick">Select any node in the sphere to trace its downstream impact set.</div>)}
                          </div>
                          <div className="insi">
                            <div className="insihd"><span className="insibadge b3">Data silo</span><span className="insititle">Weakly-linked datasets</span></div>
                            <div className="insitxt">{v.siloTxt}</div>
                            <div className="cites">{v.siloCites.map((c,i)=>(<span key={i} className="cite" onClick={c.pick}>{c.name}</span>))}</div>
                          </div>
                          <div className="insi alert">
                            <div className="insihd"><span className="insibadge b2">Anomaly</span><span className="insititle">Multi-hop call-out</span></div>
                            <div className="insitxt" style={{color:'var(--txt)',fontWeight:600,marginBottom:'6px'}}>{v.anomTitle}</div>
                            <div className="insitxt">{v.anomText}</div>
                            <div className="pathrow">{v.anomPath.map((ap,i)=>(<React.Fragment key={i}><span className="pathnode" onClick={ap.pick}>{ap.name}</span><span className="patharr">{ap.arr}</span></React.Fragment>))}</div>
                          </div>
                          <div className="insi">
                            <div className="insihd"><span className="insibadge b1">GraphRAG</span><span className="insititle">Ask the ontology</span></div>
                            <div className="askbox">
                              <textarea className="askq" rows="2" placeholder="Ask a question about this business…" value={v.askVal} onChange={v.onAsk} onKeyDown={v.askKey}></textarea>
                              <div className="askchips">{v.presetQs.map((q,i)=>(<button key={i} className="askchip" onClick={q.pick}>{q.q}</button>))}</div>
                              {v.answerShow && (
                                <div className="answer">
                                  <div className="alabel">⌖ Cited answer{v.answerThinking && (<span className="thinking"><i></i><i></i><i></i></span>)}</div>
                                  {v.answerReady && (<><div className="atxt">{v.answerTxt}</div><div className="cites">{v.answerCites.map((c,i)=>(<span key={i} className="cite" onClick={c.pick}>{c.name}</span>))}</div></>)}
                                </div>
                              )}
                            </div>
                          </div>
                        </>)}

                        {v.showNodeDetail && (<>
                          <div className="ndhd" style={{'--ac':v.ndColor}}><div className="ndicon">{v.ndStoreIcon}</div><div><div className="ndname">{v.ndName}</div><div className="nddom">{v.ndDomain}</div></div></div>
                          <div className="ndmeta"><span className="chip2"><span className="cd" style={{background:v.ndStoreColor}}></span>{v.ndStore}</span><span className="chip2">{v.ndIngest}</span><span className="chip2">{v.ndFresh}</span><span className="chip2">{v.ndRecords} rows</span></div>
                          <div className="nddesc">{v.ndDesc}</div>
                          <div className="seclbl">Schema</div>
                          <div className="schema">{v.ndSchema.map((col,i)=>(<div key={i} className="schrow"><span className="cn">{col.name}</span><span className="ct">{col.type}</span></div>))}</div>
                          <div className="seclbl">Sample rows</div>
                          <div className="tablewrap"><table className="samp"><thead><tr>{v.ndSchema.map((col,i)=>(<th key={i}>{col.name}</th>))}</tr></thead><tbody>{v.ndRows.map((row,i)=>(<tr key={i}>{row.cells.map((cell,j)=>(<td key={j}>{cell}</td>))}</tr>))}</tbody></table></div>
                          {v.ndHasUp && (<><div className="seclbl">Upstream — feeds this</div>{v.ndUpstream.map((r,i)=>(<div key={i} className="rel" onClick={r.pick}><span className="relarrow" style={{'--ac2':r.color}}>→</span><span className="relnm">{r.name}</span><span className="reltype">{r.type}</span></div>))}</>)}
                          {v.ndHasDown && (<><div className="seclbl">Downstream — depends on this</div>{v.ndDownstream.map((r,i)=>(<div key={i} className="rel" onClick={r.pick}><span className="relarrow" style={{'--ac2':r.color}}>←</span><span className="relnm">{r.name}</span><span className="reltype">{r.type}</span></div>))}</>)}
                        </>)}

                        {v.showLinkDetail && (<>
                          <div className="seclbl">Relationship</div>
                          <div className="insi"><div className="insitxt" style={{color:'var(--txt)',fontWeight:600}}>{v.ldFrom} <span style={{color:'var(--cyan2)'}}>→</span> {v.ldTo}</div><div className="ndmeta" style={{marginTop:'12px'}}><span className="chip2">{v.ldType}</span><span className="chip2">key: {v.ldKey}</span><span className="chip2">{v.ldCard}</span><span className="chip2">conf {v.ldConf}</span></div></div>
                        </>)}

                        {v.showEmptyDetail && (
                          <div className="emptypanel"><div style={{fontSize:'30px',opacity:.4}}>⌖</div><div style={{marginTop:'12px',font:"500 12.5px 'IBM Plex Sans'"}}>Click a node or link in the sphere to inspect its schema, sample rows and relationships.</div></div>
                        )}

                      </div>
                    </div>
                  </div>
                )}

                {v.isConnect && (
                  <div className="suppwrap"><div className="suppinner">
                    <div className="btitle">Connect data</div>
                    <div className="bsub" style={{marginBottom:'20px'}}>Every source — clean or messy, digital or paper. Scanned documents pass through the OCR partner, an LLM parses the JSON, and a human reviews before commit.</div>
                    <div className="srcgrid">
                      <div className="srctile"><div className="srcico">📊</div><div className="srcnm">Excel / CSV upload</div><div className="srcds">Drag in ad-hoc spreadsheets and exports.</div></div>
                      <div className="srctile"><div className="srcico">🗄️</div><div className="srcnm">Database</div><div className="srcds">Scoped read creds to Postgres / MySQL / ERP.</div></div>
                      <div className="srctile"><div className="srcico">🪣</div><div className="srcnm">S3 / object store</div><div className="srcds">Connect a bucket in place, read-only.</div></div>
                      <div className="srctile on"><div className="srcico">📝</div><div className="srcnm">Scan documents</div><div className="srcds">Hand-written ledgers → OCR → parse → review.</div></div>
                    </div>
                    <div className="seclbl" style={{marginBottom:'13px'}}>Simulated scan → parse → review · {v.ocrDocName}</div>
                    <div className="ocrflow">
                      <div className="ocrcard">
                        <div className="ocrstep"><span className="ocrn">1</span><span className="ocrt">OCR partner JSON (black-box output)</span></div>
                        <div className="code">{v.ocrJson}</div>
                        <div className="ocrstep" style={{margin:'16px 0 13px'}}><span className="ocrn">2</span><span className="ocrt">Claude → inferred schema</span></div>
                        <div className="code">{v.ocrSchema}</div>
                      </div>
                      <div className="ocrcard">
                        <div className="ocrstep"><span className="ocrn">3</span><span className="ocrt">Human review &amp; correct</span></div>
                        <table className="revtable"><thead><tr><th>Field</th><th>Parsed value</th><th>Type</th><th></th></tr></thead><tbody>{v.reviewRows.map((rr,i)=>(<tr key={i}><td style={{color:'var(--txt3)'}}>{rr.field}</td><td><input value={rr.value} onChange={rr.edit}/></td><td style={{color:'var(--txt3)'}}>{rr.type}</td><td><span className={"revtag "+rr.tagCls}>{rr.tag}</span></td></tr>))}</tbody></table>
                        <div style={{display:'flex',gap:'10px',marginTop:'16px'}}><button className="addrel" onClick={v.commitReview}>✓ Commit dataset</button>{v.reviewCommitted && (<span style={{font:"500 11.5px 'IBM Plex Mono'",color:'var(--green)',alignSelf:'center'}}>Committed → landing zone</span>)}</div>
                      </div>
                    </div>
                  </div></div>
                )}

                {v.isDescribe && (
                  <div className="suppwrap"><div className="suppinner">
                    <div className="btitle">Describe relationships</div>
                    <div className="bsub" style={{marginBottom:'20px'}}>Guard-railed authoring: pick a template, fill the blanks, add a free-text note. The LLM emits a typed link and the sphere updates. New links are highlighted.</div>
                    <div className="descgrid">
                      <div className="descbuild">
                        <div className="tmpl">
                          <select className="tsel" value={v.descA} onChange={v.setDescA}>{v.dsOptions.map(o=>(<option key={o.id} value={o.id}>{o.name}</option>))}</select>
                          <select className="tsel" value={v.descRel} onChange={v.setDescRel}>{v.relOptions.map(o=>(<option key={o.id} value={o.id}>{o.label}</option>))}</select>
                          <select className="tsel" value={v.descB} onChange={v.setDescB}>{v.dsOptions.map(o=>(<option key={o.id} value={o.id}>{o.name}</option>))}</select>
                          <span>on key</span>
                          <input className="tinput" value={v.descKey} onChange={v.setDescKey} placeholder="join_key"/>
                          <select className="tsel" value={v.descCard} onChange={v.setDescCard}><option value="1:1">1:1</option><option value="1:N">1:N</option><option value="N:1">N:1</option><option value="N:N">N:N</option></select>
                        </div>
                        <textarea className="freetext" rows="3" placeholder="Optional free-text note the LLM interprets (e.g. “only for export-grade batches”)…" value={v.descNote} onChange={v.setDescNote}></textarea>
                        <div><button className="addrel" onClick={v.addRelationship}>+ Add typed relationship → update sphere</button></div>
                      </div>
                      <div className="rellist">
                        <div className="seclbl" style={{marginBottom:'11px'}}>Current relationships · {v.relCount}</div>
                        {v.relList.map((r,i)=>(<div key={i} className={r.cls}><span className="relarrow" style={{'--ac2':r.color}}>→</span><span className="relnm" style={{fontSize:'11.5px'}}>{r.text}</span><span className="reltype">{r.type}</span>{r.removable && (<button className="rx" onClick={r.remove}>✕</button>)}</div>))}
                      </div>
                    </div>
                  </div></div>
                )}

                {v.isStorageS && (
                  <div className="suppwrap"><div className="suppinner">
                    <div className="btitle">Storage &amp; ingestion</div>
                    <div className="bsub" style={{marginBottom:'20px'}}>Per-dataset storage-router decision and continuous-ingestion mode. The router recommends a target from source structure; override any choice — persisted for the demo.</div>
                    <table className="sttable"><thead><tr><th>Dataset</th><th>Domain</th><th>Records</th><th>Router rec.</th><th>Storage target</th><th>Ingestion mode</th></tr></thead>
                      <tbody>{v.storageRows.map((sr,i)=>(<tr key={i}>
                        <td><div className="stname">{sr.name}</div></td>
                        <td><span className="chip2"><span className="cd" style={{background:sr.color}}></span>{sr.domain}</span></td>
                        <td className="stmode">{sr.records}</td>
                        <td><span className={"stbadge "+sr.recoCls}>{sr.reco}</span></td>
                        <td><select className="stsel" value={sr.storage} onChange={sr.setStorage}><option value="inplace">Connect in place</option><option value="mongo">MongoDB (doc)</option><option value="snowflake">Snowflake + Iceberg</option></select></td>
                        <td><select className="stsel" value={sr.ingest} onChange={sr.setIngest}><option value="ocr">Re-scan (OCR)</option><option value="filedrop">Scheduled file drop</option><option value="batch">Batch ELT</option><option value="cdc">Database CDC</option><option value="iot">Live IoT stream</option><option value="manual">Manual entry</option></select></td>
                      </tr>))}</tbody></table>
                  </div></div>
                )}

              </div>
            </div>
          )}
        </div>
      </div>
    );
  }
}
