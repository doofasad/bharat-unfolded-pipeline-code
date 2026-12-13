'use client';
import {useEffect,useState} from 'react';
export default function ThemeToggle(){
  const [dark,setDark]=useState(false);
  useEffect(()=>setDark(document.documentElement.dataset.theme==='dark'),[]);
  return <button aria-label={dark?"Switch to light mode":"Switch to dark mode"} type="button" className="theme-toggle" onClick={()=>{
    const root=document.documentElement;const next=root.dataset.theme!=='dark';
    if(next)root.dataset.theme='dark';else root.removeAttribute('data-theme');
    try{localStorage.setItem('bharat-theme',next?'dark':'light')}catch{}
    setDark(next);
  }}>{dark?"Light mode":"Dark mode"}</button>;
}
