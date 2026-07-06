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
      sphereView:'galaxy', selProject:null, rowStory:null, deployScn:'saas', archScn:'saas',
      search:'', hiddenDomains:{}, autoRotate:true,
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
    try{const raw=localStorage.getItem('manju-sd-v1');if(raw){const s=JSON.parse(raw);
      if(s.sysTab&&s.sysTab!=='architecture'&&s.sysTab!=='deploy')s.sysTab='architecture';
      this.setState(st=>({...st,...s,selected:null,impact:null,flowPlaying:false,selNode:null,selLink:null,answer:null,search:'',rowStory:null}));}}catch(e){}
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
    const{area,sysTab,plane,showStreaming,tech,positions,extraNodes,removedNodes,router,notes,anchor,prodTab,addedEdges,removedEdges,storageOv,ingestOv,sphereView,selProject,deployScn,archScn}=this.state;
    try{localStorage.setItem('manju-sd-v1',JSON.stringify({area,sysTab,plane,showStreaming,tech,positions,extraNodes,removedNodes,router,notes,anchor,prodTab,addedEdges,removedEdges,storageOv,ingestOv,sphereView,selProject,deployScn,archScn}));}catch(e){}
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
  optName(dec,id){const d=this.DECISIONS().find(x=>x.id===dec);if(!d)return id;const o=d.options.find(x=>x.id===id);return o?o.name:id;}
  /* where each layer physically runs, per deployment scenario (colors match A2) */
  ZONERUN(){return{
    saas:{frontend:['MANJU CLOUD','#3fe3d6'],middle:['MANJU CLOUD','#3fe3d6'],agentic:['MANJU CLOUD','#3fe3d6'],processing:['MANJU CLOUD · SHARED, RLS-ISOLATED','#3fe3d6'],storage:['MANJU CLOUD · SHARED, RLS-ISOLATED','#3fe3d6']},
    hybrid:{frontend:['MANJU CLOUD','#3fe3d6'],middle:['MANJU CLOUD · CONTROL ONLY','#3fe3d6'],agentic:['CUSTOMER VPC','#5aa6ff'],processing:['CUSTOMER VPC','#5aa6ff'],storage:['CUSTOMER VPC — DATA STAYS HERE','#5aa6ff']},
    vpc:{frontend:['MANJU CLOUD','#3fe3d6'],middle:['MANJU CLOUD','#3fe3d6'],agentic:['DEDICATED VPC · PER CUSTOMER','#e7b24d'],processing:['DEDICATED VPC · PER CUSTOMER','#e7b24d'],storage:['DEDICATED VPC · BYOK','#e7b24d']},
    airgap:{frontend:['CUSTOMER DATACENTER','#e7b24d'],middle:['CUSTOMER DATACENTER','#e7b24d'],agentic:['CUSTOMER DATACENTER · LOCAL LLM','#e7b24d'],processing:['CUSTOMER DATACENTER','#e7b24d'],storage:['CUSTOMER DATACENTER','#e7b24d']}
  };}
  /* per-scenario node overrides: label / sub swaps so the diagram tells the truth */
  SCN_NODES(){return{
    saas:{
      'dp-warehouse':{sub:'pooled · per-tenant RLS'},
      'dp-mongo':{sub:'pooled · per-tenant RLS'},
      'dp-graph':{sub:'pooled ontology · RLS'},
      'cp-agent':{sub:'Claude API via egress gateway'}},
    hybrid:{
      'cp-agent':{sub:'LLM via in-VPC endpoint'},
      'cp-provisioner':{sub:'cross-account IaC role'},
      'dp-landing':{sub:'raw zone · customer bucket'}},
    vpc:{
      'cp-provisioner':{sub:'stamps dedicated VPCs'},
      'cp-vault':{sub:'BYOK · customer-managed keys'},
      'cp-agent':{sub:'per-tenant egress gateway'}},
    airgap:{
      'cp-auth':{label:'Local Identity',sub:'Keycloak / LDAP'},
      'cp-agent':{label:'Onboarding Agent',sub:'self-hosted LLM · GPU'},
      'dp-parse':{label:'LLM Parse + Schema',sub:'local model → typed dataset'},
      'cp-provisioner':{label:'Release Bundles',sub:'signed offline updates'},
      'dp-ocr':{label:'On-prem OCR',sub:'inside the fence'},
      'dp-ingest':{label:'Offline Connectors',sub:'in-DC sources only'},
      'dp-insight':{sub:'graph algos · local GraphRAG'}}
  };}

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
    {f:'dp-flink',t:'dp-lake',tier:'stream'},{f:'dp-flink',t:'dp-mongo',tier:'stream',cond:c=>c.docStore==='mongo'},
    {f:'cp-agent',t:'dp-parse',k:'orch'},
    {f:'dp-insight',t:'cp-api',k:'orch'}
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

  /* ---------- deployment scenarios ---------- */
  DEPLOYS(){return[
    {id:'saas',icon:'☁️',name:'Shared SaaS',cost:'$',who:'SMBs · pilots · budget-first',
     summary:'One shared deployment, many tenants. Isolation is logical: every tenant gets its own schema, per-tenant encryption keys and row-level security on a consolidated Postgres-based stack. The cheapest way to start — and a tenant can graduate to a dedicated plane later without re-onboarding.',
     facts:[
       {k:'Isolation',v:'Logical — per-tenant schema + row-level security'},
       {k:'Data residency',v:'Manju cloud region of choice (EU · ME · APAC)'},
       {k:'LLM placement',v:'Shared Claude API behind an egress gateway with PII redaction + zero-retention terms'},
       {k:'Infra profile',v:'Consolidated: one Postgres (relational + graph + vector) — no per-tenant Snowflake/Neo4j'},
       {k:'Compliance',v:'SOC 2 · TLS 1.3 · AES-256 at rest · full audit log'},
       {k:'Onboarding',v:'Hours — self-serve connectors + remote FDE'}],
     pros:['Lowest cost and fastest start','Zero infra for the customer','Upgrades land for everyone at once'],
     cons:['Logical (not physical) isolation','Data lives outside the customer’s network','Noisy-neighbour risk managed by quotas'],
     boundaries:[
       {x:20,y:96,w:250,h:330,label:'CUSTOMER PREMISES',color:'#5aa6ff'},
       {x:330,y:20,w:600,h:480,label:'MANJU CLOUD · SHARED MULTI-TENANT',color:'#3fe3d6'},
       {x:965,y:160,w:180,h:150,label:'EXTERNAL AI',color:'#a78bfa'}],
     boxes:[
       {x:50,y:150,title:'ERP · databases',sub:'scoped read-only creds'},
       {x:50,y:260,title:'Files · paper scans',sub:'file drop · OCR partner'},
       {x:360,y:60,title:'Ingestion gateway',sub:'TLS · per-tenant keys'},
       {x:680,y:60,title:'Control plane',sub:'console · API · billing'},
       {x:360,y:180,w:260,h:170,title:'Shared data plane',sub:'consolidated Postgres stack',lanes:['Tenant A · schema + RLS','Tenant B · schema + RLS','Tenant C · schema + RLS']},
       {x:690,y:250,title:'LLM egress gateway',sub:'PII redaction · audit',color:'#a78bfa'},
       {x:990,y:210,w:130,title:'Claude API',sub:'zero retention'}],
     flows:[
       {d:'M 240 179 C 300 179 300 89 360 89',color:'#5aa6ff',dur:'2.6s',label:'batch / CDC',lx:262,ly:132},
       {d:'M 240 289 C 300 289 305 100 360 92',color:'#5aa6ff',dur:'3.4s'},
       {d:'M 490 118 L 490 180',color:'#3fe3d6',dur:'2s'},
       {d:'M 775 118 C 775 170 640 190 620 210',color:'#e7b24d',dur:'3s',kind:'ctl',label:'policy · tenancy',lx:730,ly:172},
       {d:'M 620 290 L 690 279',color:'#a78bfa',dur:'2.4s'},
       {d:'M 880 279 C 940 279 940 239 990 239',color:'#a78bfa',dur:'2.4s',label:'redacted context',lx:905,ly:312}]},
    {id:'hybrid',icon:'🔗',name:'Hybrid · BYOC',cost:'$$',who:'Mid-market & enterprise · data stays home',
     summary:'We operate the brain; the customer keeps the body. The control plane stays with us, but the entire data plane is provisioned by IaC inside the customer’s own cloud account. Raw data, derived insights and (optionally) the LLM never leave their VPC — only tenant metadata, health signals and provisioning commands cross the boundary.',
     facts:[
       {k:'Isolation',v:'Physical for data — the plane runs in the customer’s cloud account'},
       {k:'Data residency',v:'Customer’s own cloud region — sovereignty by construction'},
       {k:'LLM placement',v:'In-VPC private endpoint (e.g. Bedrock/Vertex) or self-hosted model'},
       {k:'Infra profile',v:'Scale-out stack in their account — they pay cloud costs directly'},
       {k:'Compliance',v:'GDPR / data-sovereignty friendly · customer’s own controls apply'},
       {k:'Onboarding',v:'Days — provisioner deploys via a cross-account role'}],
     pros:['Data never leaves the customer’s network','Their existing cloud security stack applies','We still ship updates centrally'],
     cons:['Needs a customer cloud team','Debugging crosses an org boundary','Cloud spend visible to (and paid by) customer'],
     boundaries:[
       {x:20,y:20,w:1120,h:150,label:'MANJU CLOUD · CONTROL PLANE ONLY — NO CUSTOMER DATA',color:'#3fe3d6'},
       {x:20,y:212,w:1120,h:288,label:'CUSTOMER CLOUD ACCOUNT · VPC — ALL DATA STAYS HERE',color:'#5aa6ff'}],
     boxes:[
       {x:60,y:70,title:'Operator console',sub:'FDE + customer users'},
       {x:320,y:70,title:'Control plane API',sub:'tenant metadata only'},
       {x:580,y:70,title:'Provisioner · IaC',sub:'cross-account role'},
       {x:850,y:70,title:'Vault',sub:'short-lived scoped creds'},
       {x:60,y:310,title:'Sources · ERP / files / IoT',sub:'never leave the VPC'},
       {x:340,y:270,w:260,h:170,title:'Managed data plane',sub:'full stack · in-VPC',lanes:['Lakehouse + warehouse','Graph + vector store','Insight engine + agent']},
       {x:680,y:310,title:'LLM in-VPC',sub:'private endpoint / self-hosted',color:'#a78bfa'},
       {x:930,y:310,title:'Private link',sub:'mTLS · allow-listed APIs'}],
     flows:[
       {d:'M 250 99 L 320 99',color:'#3fe3d6',dur:'2.2s'},
       {d:'M 675 128 C 675 200 500 200 480 270',color:'#e7b24d',dur:'3.2s',kind:'ctl',label:'provision · upgrade',lx:600,ly:208},
       {d:'M 945 128 C 1025 170 1025 250 1025 310',color:'#e7b24d',dur:'3.6s',kind:'ctl',label:'leased creds',lx:1052,ly:230},
       {d:'M 250 339 L 340 339',color:'#5aa6ff',dur:'2.4s',label:'data stays in-VPC',lx:250,ly:380},
       {d:'M 600 355 L 680 339',color:'#a78bfa',dur:'2.4s'},
       {d:'M 510 128 C 510 180 440 200 445 270',color:'#3fe3d6',dur:'3s',label:'API over private link',lx:395,ly:212}]},
    {id:'vpc',icon:'🏰',name:'Dedicated VPC',cost:'$$$',who:'Confidential clients · fully managed',
     summary:'A physically isolated stack per customer inside our cloud: dedicated VPC, customer-managed keys (BYOK), private connectivity back to their premises — but still fully operated by us. The middle ground for firms that demand hard isolation without running any infrastructure.',
     facts:[
       {k:'Isolation',v:'Dedicated VPC + dedicated stores per customer · BYOK'},
       {k:'Data residency',v:'Region pinned per customer contract'},
       {k:'LLM placement',v:'Per-tenant egress gateway to Claude API — or an in-VPC model on request'},
       {k:'Infra profile',v:'Scale-out: lakehouse + warehouse + graph + vector per tenant'},
       {k:'Compliance',v:'SOC 2 → ISO 27001 path · BYOK · private connectivity · per-tenant audit'},
       {k:'Onboarding',v:'Days — the provisioner stands up the whole stack from code'}],
     pros:['Hard isolation, zero customer ops','Customer holds the encryption keys','Per-tenant tuning and SLAs'],
     cons:['Highest managed cost per tenant','Fleet of stacks to operate (needs strong IaC)','Still hosted outside the customer’s network'],
     boundaries:[
       {x:20,y:120,w:230,h:280,label:'CUSTOMER PREMISES',color:'#5aa6ff'},
       {x:300,y:20,w:630,h:480,label:'MANJU CLOUD',color:'#3fe3d6'},
       {x:330,y:150,w:270,h:330,label:'CUSTOMER A · DEDICATED VPC',color:'#e7b24d'},
       {x:640,y:150,w:270,h:330,label:'CUSTOMER B · DEDICATED VPC',color:'#e7b24d'},
       {x:955,y:170,w:185,h:140,label:'EXTERNAL AI',color:'#a78bfa'}],
     boxes:[
       {x:40,y:200,title:'Customer A sources',sub:'VPN / private link'},
       {x:450,y:50,title:'Shared control plane',sub:'provisioning · SSO · billing'},
       {x:370,y:200,title:'Full stack · tenant A',sub:'lakehouse · graph · vector'},
       {x:370,y:300,title:'BYOK KMS',sub:'customer-managed keys'},
       {x:370,y:400,title:'Egress gateway',sub:'PII redaction · audit',color:'#a78bfa'},
       {x:680,y:200,title:'Full stack · tenant B',sub:'isolated twin'},
       {x:680,y:300,title:'BYOK KMS',sub:'customer-managed keys'},
       {x:985,y:210,w:130,title:'Claude API',sub:'zero retention'}],
     flows:[
       {d:'M 230 229 C 290 229 310 229 370 229',color:'#5aa6ff',dur:'2.6s',label:'private link',lx:285,ly:214},
       {d:'M 545 108 C 545 150 500 160 480 200',color:'#e7b24d',dur:'3s',kind:'ctl'},
       {d:'M 640 108 C 700 150 760 160 775 200',color:'#e7b24d',dur:'3s',kind:'ctl',label:'provision',lx:745,ly:150},
       {d:'M 465 258 L 465 300',color:'#3fe3d6',dur:'2.2s'},
       {d:'M 465 358 L 465 400',color:'#3fe3d6',dur:'2.2s'},
       {d:'M 560 429 C 800 429 900 280 985 244',color:'#a78bfa',dur:'3.4s',label:'redacted context only',lx:830,ly:390}]},
    {id:'airgap',icon:'🔒',name:'On-prem · air-gapped',cost:'$$$$',who:'Government · defense · heavily regulated',
     summary:'The entire platform — including a self-hosted open-weights LLM on the customer’s GPUs — runs inside their datacenter with no network path to us at all. Updates arrive as signed, offline release bundles; audit stays fully on-prem.',
     facts:[
       {k:'Isolation',v:'Complete — no network route between us and the deployment'},
       {k:'Data residency',v:'Customer datacenter, full stop'},
       {k:'LLM placement',v:'Self-hosted open-weights model (GPU cluster) — no external AI calls'},
       {k:'Infra profile',v:'Consolidated stack on customer hardware / private Kubernetes'},
       {k:'Compliance',v:'Air-gap · signed offline updates · SBOM per release · on-prem audit'},
       {k:'Onboarding',v:'Weeks — on-site FDE deployment and operator training'}],
     pros:['Meets the strictest sovereignty rules','Zero third-party AI exposure','Customer owns the full audit trail'],
     cons:['Highest total cost (hardware + on-site)','Slower update cadence','Weaker LLM than frontier APIs — quality gap to manage'],
     boundaries:[
       {x:20,y:60,w:250,h:180,label:'MANJU · RELEASE FACTORY',color:'#3fe3d6'},
       {x:340,y:20,w:800,h:480,label:'CUSTOMER DATACENTER · AIR-GAPPED',color:'#e7b24d'}],
     boxes:[
       {x:50,y:120,title:'Signed release bundle',sub:'images · SBOM · licenses'},
       {x:380,y:80,w:250,h:170,title:'Full platform stack',sub:'private Kubernetes',lanes:['Consolidated data plane','Ontology + insight engine','Trust / audit log']},
       {x:720,y:110,title:'Self-hosted LLM',sub:'open weights · GPU cluster',color:'#a78bfa'},
       {x:380,y:340,title:'Sources · SCADA / ERP / files',sub:'all inside the fence'},
       {x:720,y:340,title:'Operator console',sub:'admin + audit · on-prem'},
       {x:990,y:340,w:120,title:'Internet',sub:'no route',color:'#f0796b'}],
     flows:[
       {d:'M 240 149 C 300 149 320 140 380 140',color:'#e7b24d',dur:'4.5s',kind:'ctl',label:'offline transfer · one-way',lx:262,ly:120},
       {d:'M 570 340 C 560 300 540 280 520 250',color:'#5aa6ff',dur:'2.6s'},
       {d:'M 630 150 L 720 145',color:'#a78bfa',dur:'2.4s',label:'local inference',lx:640,ly:190},
       {d:'M 810 340 C 780 300 700 260 630 220',color:'#3fe3d6',dur:'3s'},
       {d:'M 910 369 L 990 369',color:'#f0796b',blocked:true,bx:915,by:358}]}
  ];}
  pickDeploy(id){this.set({deployScn:id});}
  /* ---------- nav ---------- */
  resetAll(){this.livePos={};this.set({tech:this.defaults(),positions:{},extraNodes:[],removedNodes:{},notes:{},router:{src:'paper',quality:'messy',volume:'low',freshness:'batch',residency:'none'},impact:null,selected:null});}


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
  /* ---- layer 1: projects (Context) ---- */
  curProject(){const b=this.curBiz();if(!b)return null;const s=this.state;
    if(s.selProject&&s.selProject!=='all')return(b.projects||[]).find(p=>p.id===s.selProject)||null;return null;}
  /* business scoped to a project (layer-1 drill-in) */
  projScoped(b,pid){
    const p=(b.projects||[]).find(x=>x.id===pid);if(!p)return b;
    const mem=new Set(p.members);
    return{...b,nodes:b.nodes.filter(n=>mem.has(n.id)),edges:b.edges.filter(e=>mem.has(e.a)&&mem.has(e.b))};
  }
  /* business scoped to the selected project for the sphere (galaxy drill-in) */
  sphereBiz(){
    const b=this.curBiz();if(!b)return null;const s=this.state;
    if(s.sphereView!=='project'||!s.selProject||s.selProject==='all')return b;
    return this.projScoped(b,s.selProject);
  }
  drillProject(id,node){this.sphere.ghover=null;this.set({sphereView:'project',selProject:id,selNode:node||null,selLink:null,ontoPane:node?'detail':'insights',search:'',answer:null});}
  backToGalaxy(){this.sphere.ghover=null;this.sphere.trans=null;this.set({sphereView:'galaxy',selProject:null,selNode:null,selLink:null,ontoPane:'insights',answer:null,search:''});}
  viewAllDatasets(){this.set({sphereView:'project',selProject:'all',selNode:null,selLink:null,ontoPane:'insights'});}
  /* animated transitions: zoom into one project sphere / merge all into one */
  startDrill(pid,node){
    if(this.sphere.trans)return;
    const b=this.curBiz();
    if(!b||this.state.sphereView!=='galaxy'||!this.ensureGalaxy()){this.drillProject(pid,node);return;}
    this.sphere.ghover=null;
    this.sphere.trans={mode:'drill',pid,node:node||null,t0:0,dur:900,target:this.buildSphere(this.projScoped(b,pid))};
  }
  startMerge(){
    if(this.sphere.trans)return;
    const b=this.curBiz();
    if(!b||this.state.sphereView!=='galaxy'||!this.ensureGalaxy()){this.viewAllDatasets();return;}
    this.sphere.ghover=null;
    this.sphere.trans={mode:'merge',t0:0,dur:950,target:this.buildSphere(b)};
  }
  /* reverse: animate from the current project / all-datasets sphere back out to the galaxy */
  startBack(){
    if(this.sphere.trans)return;
    const b=this.curBiz();const s=this.state;
    if(!b||s.sphereView!=='project'||!b.projects||!b.projects.length||!this.ensureGalaxy()){this.backToGalaxy();return;}
    const all=s.selProject==='all'||!s.selProject;
    const tr={mode:all?'unmerge':'undrill',pid:all?null:s.selProject,t0:0,dur:900,
      target:all?this.buildSphere(b):this.buildSphere(this.projScoped(b,s.selProject))};
    this.backToGalaxy();            // flip state to galaxy now; the transition plays on top
    this.sphere.trans=tr;           // set after backToGalaxy (it clears trans)
  }
  finishTrans(){
    const tr=this.sphere.trans;this.sphere.trans=null;if(!tr)return;
    if(tr.mode==='drill')this.drillProject(tr.pid,tr.node);
    else if(tr.mode==='merge')this.viewAllDatasets();
    /* undrill / unmerge: state is already galaxy — nothing to finalize */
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
  ensureSphere(){const b=this.sphereBiz();if(!b)return null;const sig=this.curKey()+':'+(this.state.selProject||'firm')+':'+b.edges.length+':'+b.nodes.length;
    if(this.sphere.sig!==sig){this.sphere.positions=this.buildSphere(b);this.sphere.sig=sig;}return b;}
  /* ---- galaxy layout: one small sphere per project, shared datasets in each ---- */
  ensureGalaxy(){
    const b=this.curBiz();if(!b||!b.projects||!b.projects.length)return null;
    const sig='gal:'+this.curKey()+':'+b.projects.length+':'+b.nodes.length;
    if(this.sphere.gsig===sig)return this.sphere.galaxy;
    const P=b.projects.length;const centers={};
    b.projects.forEach((p,i)=>{
      const y=P>1?(1-(i+0.5)/P*2)*0.58:0;
      const th=Math.PI*(3-Math.sqrt(5))*i+0.7;
      const r=Math.sqrt(Math.max(0.08,0.76*0.76-y*y));
      centers[p.id]={x:Math.cos(th)*r,y,z:Math.sin(th)*r};
    });
    let seed=7;const rnd=()=>{seed=(seed*1103515245+12345)&0x7fffffff;return seed/0x7fffffff;};
    const items=[];const shared={};
    b.projects.forEach(p=>{p.members.forEach(ds=>{
      if(!this.nodeById(b,ds))return;
      let x=rnd()-0.5,y=rnd()-0.5,z=rnd()-0.5;const m=Math.hypot(x,y,z)||1;
      const c=centers[p.id];const pr=0.30;
      items.push({key:p.id+':'+ds,pid:p.id,ds,x:c.x+x/m*pr,y:c.y+y/m*pr,z:c.z+z/m*pr});
      (shared[ds]=shared[ds]||[]).push(p.id);
    });});
    const arcs=[];Object.keys(shared).forEach(ds=>{const ps=shared[ds];if(ps.length<2)return;
      for(let i=0;i<ps.length-1;i++)arcs.push({ds,a:ps[i]+':'+ds,b:ps[i+1]+':'+ds});});
    this.sphere.galaxy={centers,items,arcs,shared};this.sphere.gsig=sig;
    return this.sphere.galaxy;
  }
  drawGalaxy(ctx,w,h){
    const b=this.curBiz();const g=this.ensureGalaxy();if(!b||!g)return;
    const cx=w/2,cy=h/2,R=Math.min(w,h)*0.44*this.sphere.zoom;
    const rot=this.rotMat();const hov=this.sphere.ghover;
    const pscreen={};b.projects.forEach(p=>{const r=rot(g.centers[p.id]);pscreen[p.id]={x:cx+r.x*R,y:cy+r.y*R,z:r.z};});
    const iscreen={};g.items.forEach(it=>{const r=rot({x:it.x,y:it.y,z:it.z});iscreen[it.key]={x:cx+r.x*R,y:cy+r.y*R,z:r.z};});
    const pr=0.30*R;
    this.sphere.gpscreen=pscreen;this.sphere.giscreen=iscreen;this.sphere.gpr=pr;
    const focusDs=hov&&hov.type==='ds'?hov.ds:null;
    // shared-dataset arcs between project spheres
    g.arcs.forEach(a=>{const A=iscreen[a.a],B=iscreen[a.b];if(!A||!B)return;
      const hot=focusDs===a.ds;
      ctx.strokeStyle=this.rgba('#7af0e6',hot?0.9:0.10+0.10*((A.z+B.z)/2+1));
      ctx.lineWidth=hot?1.8:1;ctx.setLineDash([5,5]);
      const mx=(A.x+B.x)/2,my=(A.y+B.y)/2-30;
      ctx.beginPath();ctx.moveTo(A.x,A.y);ctx.quadraticCurveTo(mx,my,B.x,B.y);ctx.stroke();ctx.setLineDash([]);});
    // project balls back-to-front
    const order=b.projects.slice().sort((p,q)=>pscreen[p.id].z-pscreen[q.id].z);
    order.forEach(p=>{
      const P=pscreen[p.id];const depth=(P.z+1)/2;
      const hotP=hov&&hov.type==='project'&&hov.id===p.id;
      const grad=ctx.createRadialGradient(P.x-pr*0.3,P.y-pr*0.35,pr*0.1,P.x,P.y,pr);
      grad.addColorStop(0,this.rgba(p.color,0.10+0.08*depth));grad.addColorStop(1,this.rgba(p.color,0.02));
      ctx.fillStyle=grad;ctx.beginPath();ctx.arc(P.x,P.y,pr,0,7);ctx.fill();
      ctx.strokeStyle=this.rgba(p.color,hotP?0.9:0.26+0.22*depth);ctx.lineWidth=hotP?1.8:1.1;
      ctx.beginPath();ctx.arc(P.x,P.y,pr,0,7);ctx.stroke();
      g.items.filter(it=>it.pid===p.id).sort((x,y)=>iscreen[x.key].z-iscreen[y.key].z).forEach(it=>{
        const S=iscreen[it.key];const n=this.nodeById(b,it.ds);if(!n)return;
        const d2=(S.z+1)/2;const rad=Math.max(2.4,this.recordScale(n.records)*0.36)*(0.6+0.4*d2)*this.sphere.zoom;
        const isShared=(g.shared[it.ds]||[]).length>1;const hotD=focusDs===it.ds;
        ctx.beginPath();ctx.arc(S.x,S.y,rad,0,7);
        ctx.fillStyle=this.rgba(b.domains[n.domain]||'#7e8c98',hotD?1:0.35+0.5*d2);ctx.fill();
        if(isShared){ctx.beginPath();ctx.arc(S.x,S.y,rad+2,0,7);ctx.strokeStyle=this.rgba('#7af0e6',hotD?0.95:0.15+0.35*d2);ctx.lineWidth=1;ctx.stroke();}
        if(hotD){ctx.font='600 11px IBM Plex Sans, sans-serif';ctx.textAlign='center';ctx.textBaseline='top';
          const tw=ctx.measureText(n.name).width;ctx.fillStyle='rgba(10,12,15,0.85)';ctx.fillRect(S.x-tw/2-4,S.y+rad+3,tw+8,15);
          ctx.fillStyle='#e6edf2';ctx.fillText(n.name,S.x,S.y+rad+4);}
      });
      const sharedCount=p.members.filter(m=>(g.shared[m]||[]).length>1).length;
      ctx.font='700 12.5px IBM Plex Sans, sans-serif';ctx.textAlign='center';ctx.textBaseline='top';
      ctx.fillStyle=this.rgba('#e6edf2',0.55+0.45*depth);
      ctx.fillText(p.icon+' '+p.name,P.x,P.y+pr+8);
      ctx.font='500 10.5px IBM Plex Mono, monospace';
      ctx.fillStyle=this.rgba('#8ea0ad',0.4+0.4*depth);
      ctx.fillText(p.members.length+' datasets · '+sharedCount+' shared',P.x,P.y+pr+25);
    });
  }
  /* transition frame: galaxy <-> one project (drill/undrill) or galaxy <-> merged sphere (merge/unmerge) */
  drawTrans(ctx,w,h,t){
    const tr=this.sphere.trans;const b=this.curBiz();const g=this.ensureGalaxy();
    if(!tr)return;if(!b||!g){this.finishTrans();return;}
    if(!tr.t0)tr.t0=t;
    const k=Math.min(1,(t-tr.t0)/tr.dur);
    if(k>=1){this.finishTrans();return;}
    const e=k<0.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2;
    /* f = progress toward the single big sphere; reverse modes play the same path backwards */
    const fwd=tr.mode==='drill'||tr.mode==='merge';
    const f=fwd?e:1-e;
    const late=Math.max(0,(f-0.55)/0.45);
    const cx=w/2,cy=h/2,R=Math.min(w,h)*0.44*this.sphere.zoom;
    const rot=this.rotMat();const zm=this.sphere.zoom;
    const merge=tr.mode==='merge'||tr.mode==='unmerge';
    const tgtCol=merge?'#3fe3d6':((b.projects.find(p=>p.id===tr.pid)||{}).color||'#3fe3d6');
    // final big sphere fading in: gradient + circle + rings
    const radial=ctx.createRadialGradient(cx-R*0.25,cy-R*0.3,R*0.1,cx,cy,R*1.05);
    radial.addColorStop(0,this.rgba(tgtCol,0.10*late));radial.addColorStop(0.7,'rgba(40,80,90,'+(0.04*late)+')');radial.addColorStop(1,this.rgba(tgtCol,0));
    ctx.fillStyle=radial;ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.fill();
    ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.strokeStyle=this.rgba(tgtCol,0.20*Math.max(late,merge?0:f*0.4));ctx.lineWidth=1.2;ctx.stroke();
    if(late>0){
      const ring=(fn)=>{for(let half=0;half<2;half++){ctx.beginPath();let started=false;for(let i=0;i<=64;i++){const a=i/64*Math.PI*2;const p=rot(fn(a));const front=p.z>=0;if(front!==(half===0)){started=false;continue;}const x=cx+p.x*R,y=cy+p.y*R;if(!started){ctx.moveTo(x,y);started=true;}else ctx.lineTo(x,y);}ctx.strokeStyle=half===0?'rgba(130,160,180,'+(0.16*late)+')':'rgba(130,160,180,'+(0.05*late)+')';ctx.lineWidth=1;ctx.stroke();}};
      for(let q=-2;q<=2;q++){const lat=q/3;const r=Math.sqrt(1-lat*lat);ring(a=>({x:Math.cos(a)*r,y:lat,z:Math.sin(a)*r}));}
      for(let q=0;q<3;q++){const ph=q/3*Math.PI;ring(a=>({x:Math.cos(a)*Math.cos(ph),y:Math.sin(a),z:Math.cos(a)*Math.sin(ph)}));}
    }
    // project circles: selected (or all, in merge) shrink toward the big sphere; others fade + drift away
    const pr0=0.30;
    b.projects.forEach(p=>{
      const c=g.centers[p.id];const sel=merge||p.id===tr.pid;
      const sc=sel?(1-f):(1+0.45*f);
      const ctr=rot({x:c.x*sc,y:c.y*sc,z:c.z*sc});
      const sx=cx+ctr.x*R,sy=cy+ctr.y*R;const depth=(ctr.z+1)/2;
      const pr=(sel?pr0+(1-pr0)*f:pr0)*R;
      const a=sel?(0.26+0.22*depth)*(1-f*0.85):(0.26+0.22*depth)*(1-f);
      if(a>0.01){ctx.beginPath();ctx.arc(sx,sy,pr,0,7);ctx.strokeStyle=this.rgba(p.color,a);ctx.lineWidth=1.1;ctx.stroke();}
      const la=(1-f)*(0.55+0.45*depth);
      if(la>0.02){ctx.font='700 12.5px IBM Plex Sans, sans-serif';ctx.textAlign='center';ctx.textBaseline='top';
        ctx.fillStyle=this.rgba('#e6edf2',la);ctx.fillText(p.icon+' '+p.name,sx,sy+pr+8);}
    });
    // dataset dots: lerp galaxy position -> target position on the unit sphere
    const nodePos={};
    g.items.forEach(it=>{
      const c=g.centers[it.pid];const sel=merge||it.pid===tr.pid;
      const n=this.nodeById(b,it.ds);if(!n)return;
      let px,py,pz,alpha,rad;
      if(sel){
        const tp=tr.target[it.ds]||{x:0,y:0,z:0};
        px=it.x*(1-f)+tp.x*f;py=it.y*(1-f)+tp.y*f;pz=it.z*(1-f)+tp.z*f;
        const P=rot({x:px,y:py,z:pz});const d2=(P.z+1)/2;
        const r0=Math.max(2.4,this.recordScale(n.records)*0.36)*(0.6+0.4*d2)*zm;
        const r1=this.recordScale(n.records)*(0.55+0.45*d2)*zm;
        rad=r0+(r1-r0)*f;alpha=0.45+0.55*d2;
        nodePos[it.ds]={x:cx+P.x*R,y:cy+P.y*R,z:P.z};
        ctx.beginPath();ctx.arc(cx+P.x*R,cy+P.y*R,rad,0,7);
        ctx.fillStyle=this.rgba(b.domains[n.domain]||'#7e8c98',alpha);ctx.fill();
        ctx.lineWidth=1;ctx.strokeStyle=this.rgba('#06080a',0.6*alpha);ctx.stroke();
      }else{
        px=it.x*(1+0.45*f);py=it.y*(1+0.45*f);pz=it.z*(1+0.45*f);
        const P=rot({x:px,y:py,z:pz});const d2=(P.z+1)/2;
        rad=Math.max(2.4,this.recordScale(n.records)*0.36)*(0.6+0.4*d2)*zm;
        alpha=(0.35+0.5*d2)*(1-f);
        if(alpha>0.02){ctx.beginPath();ctx.arc(cx+P.x*R,cy+P.y*R,rad,0,7);
          ctx.fillStyle=this.rgba(b.domains[n.domain]||'#7e8c98',alpha);ctx.fill();}
      }
    });
    // target edges fade in late
    if(late>0){
      const eb=merge?b:this.projScoped(b,tr.pid);
      const etype={feeds:'#3fe3d6',consumed_by:'#5aa6ff',same_entity:'#a78bfa',aggregated_into:'#e7b24d',references:'#7e8c98'};
      eb.edges.forEach(ed=>{const A=nodePos[ed.a],B=nodePos[ed.b];if(!A||!B)return;
        const depth=(A.z+B.z)/2;const da=0.32+0.5*((depth+1)/2);
        ctx.strokeStyle=this.rgba(etype[ed.type]||'#7e8c98',ed.conf*da*0.55*late);ctx.lineWidth=1;
        ctx.beginPath();ctx.moveTo(A.x,A.y);ctx.lineTo(B.x,B.y);ctx.stroke();});
    }
  }
  hitGalaxy(mx,my){
    const b=this.curBiz();const is=this.sphere.giscreen,ps=this.sphere.gpscreen,g=this.sphere.galaxy;
    if(!b||!g||!is||!ps)return null;
    let best=null,bd=10;
    g.items.forEach(it=>{const S=is[it.key];if(!S)return;const d=Math.hypot(S.x-mx,S.y-my);
      if(d<bd&&S.z>-0.95){bd=d;best={type:'ds',ds:it.ds,pid:it.pid};}});
    if(best)return best;
    let bz=-1e9;
    b.projects.forEach(p=>{const P=ps[p.id];if(!P)return;const d=Math.hypot(P.x-mx,P.y-my);
      if(d<this.sphere.gpr&&P.z>bz){bz=P.z;best={type:'project',id:p.id};}});
    return best;
  }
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
    const el=this._scanvas;if(!el)return;
    const dpr=Math.min(2,window.devicePixelRatio||1);const w=el.clientWidth,h=el.clientHeight;
    if(el.width!==Math.round(w*dpr)||el.height!==Math.round(h*dpr)){el.width=Math.round(w*dpr);el.height=Math.round(h*dpr);}
    const ctx=el.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    const dt=this.sphere.lastT?(t-this.sphere.lastT):16;this.sphere.lastT=t;
    if(this.state.autoRotate&&!this.sphere.drag){this.sphere.R=this.mul3(this.rotY(dt*0.00018),this.sphere.R);this.orthR();}
    const bz=this.curBiz();
    if(this.sphere.trans){this.drawTrans(ctx,w,h,t);return;}
    if(this.state.sphereView==='galaxy'&&bz&&bz.projects&&bz.projects.length){this.drawGalaxy(ctx,w,h);return;}
    const b=this.ensureSphere();if(!b)return;
    const curP=this.curProject();const pc=curP?curP.color:'#3fe3d6';
    const cx=w/2,cy=h/2,R=Math.min(w,h)*0.44*this.sphere.zoom;
    const rot=this.rotMat();const st=this.state;const hidden=st.hiddenDomains;
    // globe wireframe
    ctx.save();
    const radial=ctx.createRadialGradient(cx-R*0.25,cy-R*0.3,R*0.1,cx,cy,R*1.05);radial.addColorStop(0,this.rgba(pc,0.10));radial.addColorStop(0.7,'rgba(40,80,90,0.04)');radial.addColorStop(1,this.rgba(pc,0));ctx.fillStyle=radial;ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.fill();
    ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.strokeStyle=this.rgba(pc,0.20);ctx.lineWidth=1.2;ctx.stroke();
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
  hitNode(mx,my){const pr=this.sphere.screen;let best=null,bd=1e9;const b=this.sphereBiz();if(!b)return null;
    b.nodes.forEach(n=>{const P=pr[n.id];if(!P||!P.vis)return;const rad=this.recordScale(n.records)*(0.55+0.45*(P.z+1)/2)*this.sphere.zoom+5;
      const d=Math.hypot(P.x-mx,P.y-my);if(d<rad&&d<bd&&P.z>-0.9){bd=d;best=n.id;}});return best;}
  hitLink(mx,my){const pr=this.sphere.screen;const b=this.sphereBiz();if(!b)return null;let best=null,bd=6;
    b.edges.forEach(e=>{const A=pr[e.a],B=pr[e.b];if(!A||!B||!A.vis||!B.vis)return;const d=this.segDist(mx,my,A.x,A.y,B.x,B.y);if(d<bd){bd=d;best=e;}});return best;}
  segDist(px,py,x1,y1,x2,y2){const dx=x2-x1,dy=y2-y1;const l2=dx*dx+dy*dy||1;let t=((px-x1)*dx+(py-y1)*dy)/l2;t=Math.max(0,Math.min(1,t));return Math.hypot(px-(x1+t*dx),py-(y1+t*dy));}
  wireSphere(el){if(el._wired)return;el._wired=true;
    const pt=ev=>{const r=el.getBoundingClientRect();return{x:ev.clientX-r.left,y:ev.clientY-r.top};};
    el.addEventListener('pointermove',ev=>{const p=pt(ev);if(this.sphere.drag){const d=this.sphere.drag;const dx=(p.x-d.x)*0.008,dy=(p.y-d.y)*0.008;this.sphere.R=this.mul3(this.mul3(this.rotX(-dy),this.rotY(dx)),this.sphere.R);this.orthR();this.sphere.drag={x:p.x,y:p.y,moved:d.moved+Math.abs(p.x-d.x)+Math.abs(p.y-d.y)};}
      else if(this.state.sphereView==='galaxy'){if(this.sphere.trans)return;const h=this.hitGalaxy(p.x,p.y);
        const key=h?h.type+':'+(h.id||h.ds):null;const prev=this.sphere.ghover?this.sphere.ghover.type+':'+(this.sphere.ghover.id||this.sphere.ghover.ds):null;
        if(key!==prev){this.sphere.ghover=h;el.style.cursor=h?'pointer':'grab';}}
      else{const h=this.hitNode(p.x,p.y);if(h!==this.sphere.hover){this.sphere.hover=h;el.style.cursor=h?'pointer':'grab';}}});
    el.addEventListener('pointerdown',ev=>{const p=pt(ev);this.sphere.drag={x:p.x,y:p.y,moved:0,sx:p.x,sy:p.y};el.classList.add('grab');el.setPointerCapture&&el.setPointerCapture(ev.pointerId);});
    el.addEventListener('pointerup',ev=>{const d=this.sphere.drag;this.sphere.drag=null;el.classList.remove('grab');const p=pt(ev);
      if(d&&d.moved<5){
        if(this.state.sphereView==='galaxy'){if(this.sphere.trans)return;const h=this.hitGalaxy(p.x,p.y);
          if(h&&h.type==='project')this.startDrill(h.id);
          else if(h&&h.type==='ds')this.startDrill(h.pid,h.ds);}
        else{const n=this.hitNode(p.x,p.y);if(n){this.selectN(n);}else{const l=this.hitLink(p.x,p.y);if(l)this.selectL(l);else this.clearSel();}}}});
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
  setAnchor(a){if(a===this.state.anchor)return;this.sphere.ghover=null;this.sphere.trans=null;this.set({anchor:a,selNode:null,selLink:null,answer:null,askVal:'',search:'',ontoPane:'insights',reviewCommitted:false,reviewEdits:{},descA:null,descB:null,sphereView:'galaxy',selProject:null,rowStory:null});}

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
    const sb=this.sphereBiz()||b;
    // layer 1: galaxy / project navigation
    const hasProjects=!!(b.projects&&b.projects.length);
    base.isGalaxy=hasProjects&&s.sphereView==='galaxy';
    base.isProjectView=!base.isGalaxy;
    const curP=this.curProject();
    base.isAllView=s.selProject==='all'||(!hasProjects);
    base.projName=curP?curP.icon+' '+curP.name:'⛁ All datasets · whole firm';
    base.projDesc=curP?curP.desc:'Union of every project — the full firm ontology in one sphere.';
    base.projColor=curP?curP.color:'#3fe3d6';
    base.backToGalaxy=()=>this.startBack();
    base.viewAll=()=>this.viewAllDatasets();
    base.projList=(b.projects||[]).map(p=>{
      const shared=p.members.filter(m=>(b.projects||[]).some(q=>q.id!==p.id&&q.members.includes(m))).length;
      return{id:p.id,name:p.name,icon:p.icon,color:p.color,desc:p.desc,members:p.members.length,shared,open:()=>this.startDrill(p.id)};});
    base.viewAllGalaxy=()=>this.startMerge();
    // sphere chrome
    base.legendDomains=Object.keys(b.domains).map(d=>({name:d,color:b.domains[d],cls:'legitem'+(s.hiddenDomains[d]?' off':''),toggle:()=>this.toggleDomain(d)}));
    base.rotCls='sbtn'+(s.autoRotate?' on':'');base.toggleRotate=()=>this.toggleRotate();base.resetView=()=>this.resetView();
    base.searchVal=s.search;base.onSearch=e=>this.onSearch(e);
    base.sphereStat=base.isGalaxy
      ?(b.projects.length+' projects · '+b.nodes.length+' datasets · ⟡ ringed dots are shared across projects · click a sphere to enter')
      :(sb.nodes.length+' datasets · '+sb.edges.length+' links · drag to rotate · scroll to zoom');
    base.paneInsightsCls='opanseg'+(s.ontoPane==='insights'?' on':'');base.paneDetailCls='opanseg'+(s.ontoPane==='detail'?' on':'');
    base.showInsights=()=>this.set({ontoPane:'insights'});base.showDetail=()=>this.set({ontoPane:'detail'});
    base.showInsightsView=s.ontoPane==='insights'&&!base.isGalaxy;
    const detailMode=s.ontoPane==='detail'&&!base.isGalaxy;
    base.showNodeDetail=detailMode&&!!s.selNode;base.showLinkDetail=detailMode&&!!s.selLink&&!s.selNode;
    base.showEmptyDetail=detailMode&&!s.selNode&&!s.selLink;
    // insights — computed on the current sphere scope (project or whole firm)
    base.insightScope=curP?curP.icon+' '+curP.name:'whole firm';
    const C=this.betweenness(sb);let hub=sb.nodes[0].id,hv=-1;Object.keys(C).forEach(id=>{if(C[id]>hv){hv=C[id];hub=id;}});
    const hubNode=this.nodeById(sb,hub);
    base.hubName=hubNode.name;
    base.hubTxt=hubNode.name+' has the highest betweenness centrality — the most shortest-paths between datasets route through it, making it the structural bottleneck and the highest-leverage place to improve data quality.';
    base.hubCites=[hub,...this.adjList(sb,hub).slice(0,3)].map(id=>({name:this.nodeById(sb,id).name,pick:()=>this.selectN(id)}));
    const sel=s.selNode&&this.nodeById(sb,s.selNode)?s.selNode:null;
    base.blastHasSel=!!sel;base.blastNoSel=!sel;
    if(sel){const ds=this.downstream(sb,sel);base.blastName=this.nodeById(sb,sel).name;base.blastCount=ds.length;
      base.blastNodes=ds.map(id=>({name:this.nodeById(sb,id).name,pick:()=>this.selectN(id)}));}
    else{base.blastNodes=[];}
    const silo=this.silos(sb);const weak=this.weaklyLinked(sb);const siloIds=silo.length?silo:weak;
    base.siloTxt=siloIds.length?(siloIds.map(id=>this.nodeById(sb,id).name).join(', ')+' '+(siloIds.length>1?'are':'is')+' barely connected to the rest of the ontology — only low-confidence links, so they cannot yet be correlated with operations where they would add value.'):'No isolated datasets — the ontology is fully connected.';
    base.siloCites=siloIds.map(id=>({name:this.nodeById(sb,id).name,pick:()=>this.selectN(id)}));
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
      base.ndRows=n.rows.map(r=>{const story=(b.rowStories||[]).find(st2=>r.some(cell=>String(cell)===st2.rootRow));
        return{cells:r,traceable:!!story,open:story?()=>this.set({rowStory:story.id}):null};});
      base.ndProjects=(b.projects||[]).filter(p=>p.members.includes(n.id)).map(p=>({name:p.icon+' '+p.name,color:p.color,open:()=>this.drillProject(p.id,n.id)}));
      base.ndHasProjects=base.ndProjects.length>0;
      base.ndStories=(b.rowStories||[]).filter(st2=>st2.nodes.some(x=>x.ds===n.id)).map(st2=>({title:st2.title,open:()=>this.set({rowStory:st2.id})}));
      base.ndHasStories=base.ndStories.length>0;
      const up=b.edges.filter(e=>e.b===n.id).map(e=>({name:this.nodeById(b,e.a).name,type:this.relLabel(e.type),color:this.domColor(b,e.a),pick:()=>this.selectN(e.a)}));
      const down=b.edges.filter(e=>e.a===n.id).map(e=>({name:this.nodeById(b,e.b).name,type:this.relLabel(e.type),color:this.domColor(b,e.b),pick:()=>this.selectN(e.b)}));
      base.ndUpstream=up;base.ndDownstream=down;base.ndHasUp=up.length>0;base.ndHasDown=down.length>0;
    }}
    if(s.selLink){const e=s.selLink;base.ldFrom=this.nodeById(b,e.a).name;base.ldTo=this.nodeById(b,e.b).name;base.ldType=this.relLabel(e.type);base.ldKey=e.key;base.ldCard=e.card;base.ldConf=e.conf.toFixed(2);}
    // layer 3: row-level relation story overlay
    const story=(b.rowStories||[]).find(x=>x.id===s.rowStory);
    base.storyShow=!!story;
    if(story){
      const depth={};depth[story.nodes[0].id]=0;
      let changed=true;let guard=0;
      while(changed&&guard++<40){changed=false;story.links.forEach(l=>{
        if(depth[l.a]!=null&&depth[l.b]==null){depth[l.b]=depth[l.a]+1;changed=true;}
        if(depth[l.b]!=null&&depth[l.a]==null){depth[l.a]=depth[l.b]+1;changed=true;}});}
      const cols={};story.nodes.forEach(nd=>{const d2=depth[nd.id]||0;(cols[d2]=cols[d2]||[]).push(nd);});
      const maxCol=Math.max(...Object.keys(cols).map(Number));
      const dx=maxCol>=5?208:224;
      const pos={};Object.keys(cols).forEach(d2=>{cols[d2].forEach((nd,i)=>{pos[nd.id]={x:36+Number(d2)*dx,y:64+i*96+(Number(d2)%2?30:0)};});});
      const NW2=184,NH2=64;
      base.storyTitle=story.title;base.storySummary=story.summary;
      base.storyW=36+(maxCol+1)*dx+20;
      base.storyH=64+Math.max(...Object.values(cols).map(c2=>c2.length))*96+60;
      base.storyNodes=story.nodes.map(nd=>{const p2=pos[nd.id];const dsn=nd.ds?this.nodeById(b,nd.ds):null;
        return{x:p2.x,y:p2.y,label:nd.label,sub:nd.sub,
          dsName:dsn?dsn.name:(nd.ext==='s3'?'S3 · object storage':'external resource'),
          color:dsn?(b.domains[dsn.domain]||'#7e8c98'):'#e7b24d',ext:!dsn,
          open:dsn?()=>this.set({rowStory:null,selNode:nd.ds,selLink:null,ontoPane:'detail'}):null};});
      base.storyLinks=story.links.map(l=>{const A=pos[l.a],B=pos[l.b];
        const same=A.x===B.x;const x1=same?A.x+NW2/2:A.x+NW2,y1=same?A.y+NH2:A.y+NH2/2;
        const x2=same?B.x+NW2/2:B.x,y2=same?B.y:B.y+NH2/2;
        return{x1,y1,x2,y2,via:l.via,by:l.by,conf:l.conf,ai:l.by==='ai',
          lx:(x1+x2)/2,ly:(y1+y2)/2-7};});
      base.closeStory=()=>this.set({rowStory:null});
    }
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
    const stream=s.showStreaming;
    const gnodes=this.graphNodes(c,stream);
    const lbl=s._lbl||{};
    const planeName={control:'Control plane',data:'Per-customer data plane',external:'External service'};
    const scnOv=this.SCN_NODES()[s.archScn]||{};
    const nodes=gnodes.map(n=>{
      const dim=s.plane!=='both'&&n.pl!==s.plane&&n.g!=='external';
      const cls='anode g-'+n.g+(s.selected===n.id?' sel':'')+(s.flash[n.id]?' flash':'')+(dim?' dim':'');
      const iconKey=n.tech?c[n.tech]:n.id;
      const ov=scnOv[n.id]||{};
      return{id:n.id,label:lbl[n.id]||ov.label||n.label,sub:ov.sub||n.sub,what:n.what||'',group:n.g,layer:n.layer||'',tech:ov.label?'':(n.tech?this.optName(n.tech,c[n.tech]):(n.extra?'custom':'')),iconKey,cls};
    });
    const zonerun=this.ZONERUN()[s.archScn]||this.ZONERUN().saas;
    const zones=this.LAYERS().map(l=>{const run=zonerun[l.id]||[l.name,l.color];
      return{id:l.id,name:l.name+'  ·  '+run[0],color:run[1]};});
    const pulseCol={prov:'#e7b24d',orch:'#a78bfa'};
    const edges=this.EDGE_DEFS().filter(e=>!e.cond||e.cond(c)).filter(e=>{
      const ids=new Set(gnodes.map(n=>n.id));return ids.has(e.f)&&ids.has(e.t)&&(e.tier!=='stream'||stream);
    }).map((e,i)=>{
      const k=e.k||'';const hot=s.flash[e.f]||s.flash[e.t];
      let cls='aedge'+(k?' '+k:'')+(e.tier==='stream'?' stream':'')+(hot?' hot':'');
      return{id:e.f+'__'+e.t,cls,marker:hot?'url(#arrowhot)':'url(#arrow)',
        pulse:e.tier==='stream'?'#f0796b':(pulseCol[k]||'#3fe3d6'),dur:(2.4+(i%5)*0.45).toFixed(2)+'s'};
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
    const deploys=this.DEPLOYS();
    const dpCur=deploys.find(x=>x.id===s.deployScn)||deploys[0];
    const deployScns=deploys.map(sc=>({id:sc.id,icon:sc.icon,name:sc.name,who:sc.who,cost:sc.cost,cls:'scncard'+(sc.id===dpCur.id?' on':''),pick:()=>this.pickDeploy(sc.id)}));
    const archScns=deploys.map(sc=>({id:sc.id,icon:sc.icon,name:sc.name.replace(' · BYOC','').replace('On-prem · ',''),cls:'segbtn'+(sc.id===s.archScn?' on':''),pick:()=>this.set({archScn:sc.id})}));

    return{
      sysCls:'areabtn'+(s.area==='system'?' on':''),prodCls:'areabtn'+(s.area==='product'?' on':''),
      isSystem:s.area==='system',isProduct:s.area==='product',
      goSystem:()=>this.set({area:'system'}),goProduct:()=>this.set({area:'product'}),resetAll:()=>this.resetAll(),
      tabArch:'subtab'+(s.sysTab==='architecture'?' on':''),tabDeploy:'subtab'+(s.sysTab==='deploy'?' on':''),
      goArch:()=>this.set({sysTab:'architecture',selected:null}),goDeploy:()=>this.set({sysTab:'deploy'}),
      isArch:s.sysTab==='architecture',isDeploy:s.sysTab==='deploy',
      deployScns,dp:dpCur,archScns,
      planeBoth:'segbtn'+(s.plane==='both'?' on':''),planeControl:'segbtn'+(s.plane==='control'?' on':''),planeData:'segbtn'+(s.plane==='data'?' on':''),
      setPlaneBoth:()=>this.set({plane:'both'}),setPlaneControl:()=>this.set({plane:'control'}),setPlaneData:()=>this.set({plane:'data'}),
      streamCls:'toggle'+(s.showStreaming?' on':''),toggleStream:()=>this.set({showStreaming:!s.showStreaming}),
      addNode:()=>this.addNode(),autoLayout:()=>this.autoLayout(),
      canvasRef:el=>{this._canvas=el;if(el)this._wire();},worldRef:el=>this._world=el,edgesRef:el=>this._edges=el,
      zoomIn:()=>this.zoomBy(1.15),zoomOut:()=>this.zoomBy(0.87),zoomFit:()=>this.zoomFit(),
      nodes,edges,zones,selectedNode:selected,closeNode:()=>this.closeNode(),editLabel:e=>this.editLabel(e),deleteNode:()=>this.deleteNode(),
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
                <button className={v.tabDeploy} onClick={v.goDeploy}><span className="ix">A2</span>Deployment Scenarios</button>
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
                    <span className="lbl" style={{marginLeft:'10px'}}>Scenario</span>
                    <div className="seg">
                      {v.archScns.map(sc=>(<button key={sc.id} className={sc.cls} onClick={sc.pick}>{sc.icon} {sc.name}</button>))}
                    </div>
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
                        {v.edges.map(e=>(<g key={e.id}>
                          <path id={'ap-'+e.id} className={e.cls} data-edge={e.id} markerEnd={e.marker}/>
                          <circle r="3" fill={e.pulse} className="apulse">
                            <animateMotion dur={e.dur} repeatCount="indefinite"><mpath href={'#ap-'+e.id}/></animateMotion>
                          </circle>
                        </g>))}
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

                {v.isDeploy && (
                  <div className="deploywrap">
                    <div className="boardhead" style={{maxWidth:'1280px',margin:'0 auto'}}>
                      <div><div className="btitle">Deployment Scenarios</div><div className="bsub">Same logical architecture, four physical bindings — from pooled budget SaaS to a fully air-gapped datacenter. Pick a scenario to see where the data plane, the trust boundaries and the LLM live, with the flows that actually cross each boundary.</div></div>
                    </div>
                    <div className="scnrow">
                      {v.deployScns.map(sc=>(
                        <button key={sc.id} className={sc.cls} onClick={sc.pick}>
                          <span className="scnico">{sc.icon}</span>
                          <span className="scnmain"><span className="scnname">{sc.name}</span><span className="scnwho">{sc.who}</span></span>
                          <span className="scncost">{sc.cost}</span>
                        </button>
                      ))}
                    </div>
                    <div className="dpgrid">
                      <div className="dpdiag">
                        <svg viewBox="0 0 1160 520" className="dpsvg" preserveAspectRatio="xMidYMid meet">
                          <defs>
                            <marker id="dparr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="rgba(150,170,190,.55)"/></marker>
                          </defs>
                          {v.dp.boundaries.map((bd,i)=>(<g key={i}>
                            <rect x={bd.x} y={bd.y} width={bd.w} height={bd.h} rx="14" className="dpbound" style={{stroke:bd.color,fill:'transparent'}}/>
                            <rect x={bd.x} y={bd.y} width={bd.w} height={bd.h} rx="14" style={{fill:bd.color,opacity:0.03,stroke:'none'}}/>
                            <text x={bd.x+16} y={bd.y+22} className="dpboundlbl" style={{fill:bd.color}}>{bd.label}</text>
                          </g>))}
                          {v.dp.flows.map((f,i)=>(<g key={'f'+i}>
                            <path d={f.d} className={'dpflow'+(f.kind?' '+f.kind:'')+(f.blocked?' blocked':'')} style={{stroke:f.color}} markerEnd={f.blocked?undefined:'url(#dparr)'}/>
                            {!f.blocked && [0,1].map(k=>(
                              <circle key={k} r="3.4" fill={f.color} className="dppulse">
                                <animateMotion dur={f.dur||'3s'} begin={(-k*(parseFloat(f.dur||'3')/2))+'s'} repeatCount="indefinite" path={f.d}/>
                              </circle>
                            ))}
                            {f.blocked && (<text x={f.bx} y={f.by} className="dpblocked">✕ no route</text>)}
                            {f.label && (<text x={f.lx} y={f.ly} className="dpflowlbl">{f.label}</text>)}
                          </g>))}
                          {v.dp.boxes.map((bx,i)=>(<g key={'b'+i}>
                            <rect x={bx.x} y={bx.y} width={bx.w||190} height={bx.h||58} rx="9" className="dpbox" style={bx.color?{stroke:bx.color}:null}/>
                            <text x={bx.x+12} y={bx.y+23} className="dpboxttl">{bx.title}</text>
                            {bx.sub && (<text x={bx.x+12} y={bx.y+40} className="dpboxsub">{bx.sub}</text>)}
                            {(bx.lanes||[]).map((ln,j)=>(<g key={j}>
                              <rect x={bx.x+12} y={bx.y+52+j*36} width={(bx.w||190)-24} height={28} rx="6" className="dplane"/>
                              <text x={bx.x+22} y={bx.y+52+j*36+18} className="dplanetxt">{ln}</text>
                            </g>))}
                          </g>))}
                        </svg>
                      </div>
                      <div className="dpfacts">
                        <div className="dpsummary">{v.dp.summary}</div>
                        {v.dp.facts.map((f,i)=>(<div key={i} className="dpfact"><div className="k">{f.k}</div><div className="v">{f.v}</div></div>))}
                        <div className="dppros">
                          {v.dp.pros.map((p,i)=>(<div key={'p'+i} className="dpp plus">+ {p}</div>))}
                          {v.dp.cons.map((p,i)=>(<div key={'c'+i} className="dpp minus">− {p}</div>))}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

              </div>
            </div>
          )}

          {v.isProduct && (
            <div className="prodarea">
              <div className="subnav">
                <button className={v.tabSphere} onClick={v.goSphere}><span className="ix">B1</span>Ontology Sphere</button>
                <button className={v.tabConnect} onClick={v.goConnect}><span className="ix">B2</span>Connect Data</button>
                <button className={v.tabDescribe} onClick={v.goDescribe}><span className="ix">B3</span>Describe Relationships</button>
                <button className={v.tabStorage} onClick={v.goStorageS}><span className="ix">B4</span>Storage &amp; Ingestion</button>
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
                        {v.isProjectView && (<div className="searchbox"><span style={{color:'var(--txt3)',fontSize:'12px'}}>⌕</span><input placeholder="Search datasets…" value={v.searchVal} onChange={v.onSearch}/></div>)}
                        <div className="legend">{v.legendDomains.map((dm,i)=>(<div key={i} className={dm.cls} onClick={dm.toggle}><span className="legdot" style={{color:dm.color,background:dm.color}}></span>{dm.name}</div>))}</div>
                      </div>
                      {v.isProjectView && (
                        <div className="projbar" style={{'--pc':v.projColor}}>
                          <button className="sbtn" onClick={v.backToGalaxy}>‹ Projects</button>
                          <div className="projmeta"><div className="pn">{v.projName}</div><div className="pd">{v.projDesc}</div></div>
                          {!v.isAllView && (<button className="sbtn" onClick={v.viewAll}>⛁ All datasets</button>)}
                        </div>
                      )}
                      <div className="spherebtns"><button className={v.rotCls} onClick={v.toggleRotate}>⟳ Auto-rotate</button><button className="sbtn" onClick={v.resetView}>⊡ Reset view</button></div>
                      <div className="spherestat">{v.sphereStat}</div>
                    </div>
                    <div className="ontopanel">
                      {v.isGalaxy
                        ? (<div className="opanelhd"><div className="galhd">Projects · relation layer 1</div></div>)
                        : (<div className="opanelhd"><button className={v.paneInsightsCls} onClick={v.showInsights}>Insights</button><button className={v.paneDetailCls} onClick={v.showDetail}>Detail</button></div>)}
                      <div className="opanbody">

                        {v.isGalaxy && (<>
                          <div className="galintro">A firm decomposes into <b>projects</b> — product lines / BAU, initiatives, monitoring &amp; incident response. Datasets are <b>resources</b>: the same dataset can serve several projects at once (dots with a <span style={{color:'var(--cyan2)'}}>⟡ ring</span>, joined by dashed arcs). Click a sphere to enter that project&apos;s ontology.</div>
                          {v.projList.map(p=>(
                            <div key={p.id} className="projcard" onClick={p.open} style={{'--pc':p.color}}>
                              <div className="pchd"><span className="pcicon">{p.icon}</span><span className="pcname">{p.name}</span></div>
                              <div className="pcdesc">{p.desc}</div>
                              <div className="pcmeta"><span>{p.members} datasets</span><span className="pcshared">⟡ {p.shared} shared</span></div>
                            </div>
                          ))}
                          <div className="projcard all" onClick={v.viewAllGalaxy} style={{'--pc':'#3fe3d6'}}>
                            <div className="pchd"><span className="pcicon">⛁</span><span className="pcname">All datasets</span></div>
                            <div className="pcdesc">The whole-firm ontology in a single sphere — the union of every project.</div>
                          </div>
                        </>)}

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
                            <div className="insihd"><span className="insibadge b2">Anomaly</span><span className="insititle">Multi-hop call-out</span><span className="scripted">scripted demo</span></div>
                            <div className="insitxt" style={{color:'var(--txt)',fontWeight:600,marginBottom:'6px'}}>{v.anomTitle}</div>
                            <div className="insitxt">{v.anomText}</div>
                            <div className="pathrow">{v.anomPath.map((ap,i)=>(<React.Fragment key={i}><span className="pathnode" onClick={ap.pick}>{ap.name}</span><span className="patharr">{ap.arr}</span></React.Fragment>))}</div>
                          </div>
                          <div className="insi">
                            <div className="insihd"><span className="insibadge b1">GraphRAG</span><span className="insititle">Ask the ontology</span><span className="scripted">scripted demo</span></div>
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
                          {v.ndHasProjects && (<><div className="seclbl">Projects using this dataset · layer 1</div>
                            <div className="cites">{v.ndProjects.map((p,i)=>(<span key={i} className="cite proj" style={{'--pc':p.color}} onClick={p.open}>{p.name}</span>))}</div></>)}
                          {v.ndHasStories && (<><div className="seclbl">Row-level traces · layer 3</div>
                            <div className="storychips">{v.ndStories.map((st2,i)=>(<button key={i} className="storychip" onClick={st2.open}>⤳ {st2.title}</button>))}</div></>)}
                          <div className="seclbl">Schema</div>
                          <div className="schema">{v.ndSchema.map((col,i)=>(<div key={i} className="schrow"><span className="cn">{col.name}</span><span className="ct">{col.type}</span></div>))}</div>
                          <div className="seclbl">Sample rows</div>
                          <div className="tablewrap"><table className="samp"><thead><tr>{v.ndSchema.map((col,i)=>(<th key={i}>{col.name}</th>))}</tr></thead><tbody>{v.ndRows.map((row,i)=>(<tr key={i} className={row.traceable?'traceable':''} onClick={row.open||undefined} title={row.traceable?'Trace this row across datasets':undefined}>{row.cells.map((cell,j)=>(<td key={j}>{cell}</td>))}</tr>))}</tbody></table></div>
                          {v.ndHasStories && (<div className="tracetip">Highlighted rows are traceable — click one to open its row-level relation graph.</div>)}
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

                    {v.storyShow && (
                      <div className="storyoverlay" onClick={v.closeStory}>
                        <div className="storybox" onClick={e=>e.stopPropagation()}>
                          <div className="storyhd">
                            <div><div className="storyttl">⤳ {v.storyTitle}</div><div className="storysub">{v.storySummary}</div></div>
                            <div className="storyleg"><span className="lg"><i className="lgline human"></i>pinned by human · key join</span><span className="lg"><i className="lgline ai"></i>AI-inferred · confidence</span></div>
                            <button className="dclose" onClick={v.closeStory}>✕</button>
                          </div>
                          <div className="storycanvas">
                            <div className="storyinner" style={{width:v.storyW+'px',height:v.storyH+'px'}}>
                              <svg className="storysvg" width={v.storyW} height={v.storyH}>
                                <defs><marker id="rowarr" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="rgba(122,240,230,.75)"/></marker></defs>
                                {v.storyLinks.map((l,i)=>(<g key={i}>
                                  <path d={`M ${l.x1} ${l.y1} C ${(l.x1+l.x2)/2} ${l.y1} ${(l.x1+l.x2)/2} ${l.y2} ${l.x2} ${l.y2}`} className={'rowlink'+(l.ai?' ai':'')} markerEnd="url(#rowarr)"/>
                                  <text x={l.lx} y={l.ly} className="rowvia" textAnchor="middle">{l.via}{l.ai?(' · '+Math.round(l.conf*100)+'%'):''}</text>
                                </g>))}
                              </svg>
                              {v.storyNodes.map((nd,i)=>(
                                <div key={i} className={'rowcard'+(nd.ext?' ext':'')+(i===0?' root':'')+(nd.open?' linked':'')} style={{left:nd.x+'px',top:nd.y+'px','--rc':nd.color}} onClick={nd.open||undefined}>
                                  <div className="rcds">{nd.dsName}</div>
                                  <div className="rclabel">{nd.label}</div>
                                  <div className="rcsub">{nd.sub}</div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      </div>
                    )}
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
