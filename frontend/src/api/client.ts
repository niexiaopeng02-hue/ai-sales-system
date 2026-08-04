const BASE = import.meta.env.VITE_API_URL || '/api'
export class ApiError extends Error { constructor(public status:number, message:string){super(message)} }
export async function api<T>(path:string, init:RequestInit={}):Promise<T>{
  const token=localStorage.getItem('token'); const headers=new Headers(init.headers)
  if(token) headers.set('Authorization',`Bearer ${token}`)
  if(init.body && !(init.body instanceof FormData)) headers.set('Content-Type','application/json')
  const res=await fetch(`${BASE}${path}`,{...init,headers}); if(res.status===204) return undefined as T
  const data=await res.json().catch(()=>({})); if(!res.ok) throw new ApiError(res.status,data?.error?.message||'请求失败'); return data
}

