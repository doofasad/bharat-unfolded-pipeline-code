import './style.css';
export const metadata = {title:'Bharat Unfolded | Progress', robots:{index:false,follow:false},
  description:'Private production progress for Bharat Unfolded.'};
const applyTheme = `try{if(localStorage.getItem('bharat-theme')==='dark')document.documentElement.setAttribute('data-theme','dark')}catch{}`;
export default function Layout({children}){return <html lang="en" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{__html:applyTheme}} /></head><body>{children}</body></html>}
