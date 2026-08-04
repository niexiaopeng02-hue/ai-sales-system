import {fireEvent,render,screen,waitFor} from '@testing-library/react'
import {QueryClient,QueryClientProvider} from '@tanstack/react-query'
import {MemoryRouter} from 'react-router-dom'
import {beforeEach,describe,expect,it,vi} from 'vitest'
import App from '../App'

const me={id:'u1',workspace_id:'w1',email:'admin@example.com',role:'admin',is_active:true}
const company={id:'c1',workspace_id:'w1',name:'演示设备企业',industry:'制造业',region:'华东',employee_range:'50-99',crm_status:'prospect',sources:[],contacts:[],contact_points:[]}
function json(data:any,status=200){return new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}})}
function mount(path:string){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><App/></MemoryRouter></QueryClientProvider>)}
function mockRoutes(routes:Record<string,any>){globalThis.fetch=vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{const url=String(input);const key=Object.keys(routes).filter(k=>url.includes(k)).at(-1);const value=key?routes[key]:{};const result=typeof value==='function'?await value(init,url):value;return result instanceof Response?result:json(result)}) as any}
const draft=(status:string)=>({id:`d-${status}`,subject:`${status} 沟通建议`,content:'AI 草稿，发送前请人工审核。',status,created_at:new Date().toISOString()})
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
