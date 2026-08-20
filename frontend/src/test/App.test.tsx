import {fireEvent,render,screen,waitFor,within} from '@testing-library/react'
import {QueryClient,QueryClientProvider} from '@tanstack/react-query'
import {MemoryRouter} from 'react-router-dom'
import {beforeEach,describe,expect,it,vi} from 'vitest'
import App from '../App'

type Row=Record<string,any>

const me={id:'u1',workspace_id:'w1',email:'admin@example.com',role:'admin',is_active:true}
const company={id:'c1',workspace_id:'w1',name:'演示设备企业',industry:'制造业',region:'华东',employee_range:'50-99',crm_status:'prospect',sources:[],contacts:[],contact_points:[]}
function json(data:any,status=200){return new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}})}
function mount(path:string){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><App/></MemoryRouter></QueryClientProvider>)}
function mockRoutes(routes:Record<string,any>){globalThis.fetch=vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{const url=String(input);const key=Object.keys(routes).filter(k=>url.includes(k)).at(-1);const value=key?routes[key]:{};const result=typeof value==='function'?await value(init,url):value;return result instanceof Response?result:json(result)}) as any}
const draft=(status:string)=>({id:`d-${status}`,subject:`${status} 沟通建议`,content:'AI 草稿，发送前请人工审核。',status,created_at:new Date().toISOString()})
const lead={id:'l1',campaign_id:'lc1',company_name:'Mock智能包装设备',website:'https://mock.example',industry:'包装机械',region:'华东',overall_score:88,recommended_product_name:'设备制造企业AI知识库',knowledge_base_signals:['产品目录','FAQ'],status:'qualified',research_status:'completed',qualification_status:'qualified',duplicate_reason:null,score_details:{industry_score:{score:20,reason:'行业匹配',evidence:[{text:'包装机械',source_url:'https://mock.example'}]}},signals_json:[{signal:'has_product_catalog',value:true,evidence:[{text:'产品目录',source_url:'https://mock.example'}]}],pain_points:['资料分散'],website_summary:'官网包含产品中心和案例',business_summary:'包装设备制造'}
const leadCampaign={id:'lc1',name:'机械自动化设备企业',target_market:'设备制造',target_industries:['包装机械'],target_regions:['华东'],keywords:['产品中心'],min_score:65,status:'draft',last_run_at:null,candidate_count:1,qualified_count:1}
function leadRoutes(items:Row[]=[lead]){return {'/auth/me':me,'/lead-discovery/campaigns':[leadCampaign],'/lead-discovery/candidates?page_size=100':{items,total:items.length,page:1,page_size:100},'/lead-discovery/candidates/l1':lead}}
beforeEach(()=>localStorage.setItem('token','test-token'))

describe('关键销售流程',()=>{
  it('展示登录表单',()=>{localStorage.clear();mount('/login');expect(screen.getByRole('heading',{name:'登录工作空间'})).toBeInTheDocument();expect(screen.getByLabelText('邮箱')).toBeInTheDocument()})
  it('展示企业列表',async()=>{mockRoutes({'/auth/me':me,'/companies?':{items:[{...company,latest_score:82}],total:1,page:1,page_size:20}});mount('/companies');expect(await screen.findByText('演示设备企业')).toBeInTheDocument();expect(screen.getByText('82')).toBeInTheDocument()})
  it('完成导入预览',async()=>{mockRoutes({'/auth/me':me,'/imports/preview':{rows:[{name:'演示企业'}],total:1,errors:[],valid:true}});const view=mount('/imports');const file=new File(['name\n演示企业'],'companies.csv',{type:'text/csv'});fireEvent.change(view.container.querySelector('input[type="file"]')!,{target:{files:[file]}});fireEvent.click(screen.getByRole('button',{name:'预览校验'}));expect(await screen.findByText('格式校验通过，可以导入。')).toBeInTheDocument()})
  it('展示 AI 分析详情和依据',async()=>{mockRoutes({'/auth/me':me,'/companies/c1':company,'/analyses?company_id=c1':[{id:'a1',score:78,confidence:.76,recommended_offer:'AI 知识库',pain_points_json:['资料分散'],evidence_json:['公开资料依据']} ]});mount('/companies/c1');expect(await screen.findByText('AI 知识库')).toBeInTheDocument();expect(screen.getByText('公开资料依据')).toBeInTheDocument()})
  it('可更新 CRM 状态',async()=>{mockRoutes({'/auth/me':me,'/companies/c1':company,'/analyses?company_id=c1':[]});mount('/companies/c1');const select=await screen.findByLabelText('CRM 状态');fireEvent.change(select,{target:{value:'qualified'}});await waitFor(()=>expect(globalThis.fetch).toHaveBeenCalledWith(expect.stringContaining('/companies/c1'),expect.objectContaining({method:'PATCH'})))})
})

describe('销售草稿审批状态机界面',()=>{
  it('draft 显示批准和拒绝按钮',async()=>{mockRoutes({'/auth/me':me,'/sales-drafts':[draft('draft')]});mount('/drafts');expect(await screen.findByText('draft 沟通建议')).toBeInTheDocument();expect(screen.getByRole('button',{name:'批准'})).toBeInTheDocument();expect(screen.getByRole('button',{name:'拒绝'})).toBeInTheDocument()})

  it('rejected 只显示批准按钮',async()=>{mockRoutes({'/auth/me':me,'/sales-drafts':[draft('rejected')]});mount('/drafts');expect(await screen.findByText('rejected 沟通建议')).toBeInTheDocument();expect(screen.getByRole('button',{name:'批准'})).toBeInTheDocument();expect(screen.queryByRole('button',{name:'拒绝'})).not.toBeInTheDocument()})

  it('approved 隐藏审批按钮并显示只读状态',async()=>{mockRoutes({'/auth/me':me,'/sales-drafts':[draft('approved')]});mount('/drafts');expect(await screen.findByText('approved 沟通建议')).toBeInTheDocument();expect(screen.queryByRole('button',{name:'批准'})).not.toBeInTheDocument();expect(screen.queryByRole('button',{name:'拒绝'})).not.toBeInTheDocument();expect(screen.getByLabelText('审批状态')).toHaveTextContent('已批准');expect(screen.getByRole('button',{name:'发送（尚未启用）'})).toBeDisabled()})

  it('请求过程中禁用同一草稿的审批按钮',async()=>{let finish!:(value:Response)=>void;const pending=new Promise<Response>(resolve=>{finish=resolve});const item=draft('draft');mockRoutes({'/auth/me':me,'/sales-drafts':[item],'/decision':()=>pending});mount('/drafts');const approve=await screen.findByRole('button',{name:'批准'});fireEvent.click(approve);expect(await screen.findByRole('button',{name:'处理中…'})).toBeDisabled();expect(screen.getByRole('button',{name:'拒绝'})).toBeDisabled();finish(json({...item,status:'approved'}));await screen.findByText('已批准')})

  it('409 审批错误会显示在页面',async()=>{mockRoutes({'/auth/me':me,'/sales-drafts':[draft('draft')],'/decision':json({error:{code:'http_409',message:'非法草稿状态转换：approved → approved'}},409)});mount('/drafts');fireEvent.click(await screen.findByRole('button',{name:'批准'}));expect(await screen.findByText('非法草稿状态转换：approved → approved')).toBeInTheDocument();expect(screen.getByRole('button',{name:'批准'})).toBeEnabled()})

  it('快速重复点击只提交一次并更新为已批准',async()=>{let calls=0;const item=draft('draft');mockRoutes({'/auth/me':me,'/sales-drafts':[item],'/decision':()=>{calls+=1;return {...item,status:'approved'}}});mount('/drafts');const approve=await screen.findByRole('button',{name:'批准'});fireEvent.click(approve);fireEvent.click(approve);expect(await screen.findByText('已批准')).toBeInTheDocument();expect(calls).toBe(1);expect(screen.queryByRole('button',{name:'批准'})).not.toBeInTheDocument();expect(screen.queryByRole('button',{name:'拒绝'})).not.toBeInTheDocument()})
})

describe('AI 获客界面',()=>{
  it('渲染获客任务和候选列表',async()=>{mockRoutes(leadRoutes());mount('/lead-discovery');expect(await screen.findByRole('heading',{name:'AI 获客'})).toBeInTheDocument();expect(await screen.findByText('机械自动化设备企业')).toBeInTheDocument();expect(screen.getByText('Mock智能包装设备')).toBeInTheDocument()})
  it('显示候选评分和推荐产品',async()=>{mockRoutes(leadRoutes());mount('/lead-discovery');const row=(await screen.findByText('Mock智能包装设备')).closest('tr')!;expect(within(row).getByText('88')).toBeInTheDocument();expect(within(row).getByText('设备制造企业AI知识库')).toBeInTheDocument();expect(within(row).getByText('High')).toBeInTheDocument()})
  it('按 High 筛选候选',async()=>{mockRoutes(leadRoutes());mount('/lead-discovery');fireEvent.change(await screen.findByLabelText('评分筛选'),{target:{value:'High'}});await waitFor(()=>expect(globalThis.fetch).toHaveBeenCalledWith(expect.stringContaining('grade=High'),expect.anything()))})
  it('查看研究详情和可点击证据',async()=>{mockRoutes(leadRoutes());mount('/lead-discovery');fireEvent.click(await screen.findByRole('button',{name:'查看研究详情'}));expect(await screen.findByText('行业匹配')).toBeInTheDocument();expect(screen.getByRole('link',{name:'来源'})).toHaveAttribute('href','https://mock.example')})
  it('合格候选可执行导入 CRM 请求',async()=>{mockRoutes({...leadRoutes(),'/import':{candidate:{...lead,status:'imported'},created:true,company_id:'c2'}});mount('/lead-discovery');const button=await screen.findByRole('button',{name:'导入 CRM'});expect(button).toBeEnabled();fireEvent.click(button);await waitFor(()=>expect(globalThis.fetch).toHaveBeenCalledWith(expect.stringContaining('/lead-discovery/candidates/l1/import'),expect.objectContaining({method:'POST'})))})
  it('显示重复状态并禁用导入',async()=>{const duplicate={...lead,id:'l2',company_name:'重复企业',status:'duplicate',duplicate_reason:'官网 domain 完全相同'};mockRoutes(leadRoutes([duplicate]));mount('/lead-discovery');const row=(await screen.findByText('重复企业')).closest('tr')!;expect(within(row).getByText('重复')).toBeInTheDocument();expect(within(row).getByText('官网 domain 完全相同')).toBeInTheDocument();expect(within(row).getByRole('button',{name:'导入 CRM'})).toBeDisabled()})
  it('显示研究错误状态',async()=>{const failed={...lead,id:'l3',company_name:'研究失败企业',overall_score:null,status:'error',research_status:'failed',fit_reason:null,knowledge_base_signals:[]};mockRoutes(leadRoutes([failed]));mount('/lead-discovery');const row=(await screen.findByText('研究失败企业')).closest('tr')!;expect(within(row).getByText('错误')).toBeInTheDocument();expect(within(row).getByRole('button',{name:'重新评分'})).toBeDisabled()})
})
