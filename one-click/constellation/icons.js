const icons={
cloud:'M6 18a4 4 0 0 1-.5-8 6.5 6.5 0 0 1 12.6-.5A4.3 4.3 0 0 1 18 18z',
rack:'M3 4h18v6H3zM3 14h18v6H3zM6 7h6M6 17h6M18 7h.1M18 17h.1',
fork:'M12 22V3m-3 3 3-3 3 3M12 16H6a3 3 0 0 1-3-3V8m-2 2 2-2 2 2M12 16h6a3 3 0 0 0 3-3V8m-2 2 2-2 2 2',
nodes:'M6 8l5 8 7-10M6 8l12-2M11 16l8 3 M8 7a2.6 2.6 0 1 0-5 0 2.6 2.6 0 1 0 5 0M14 17a3 3 0 1 0-6 0 3 3 0 1 0 6 0M21 5a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0M21 19a1.5 1.5 0 1 0-3 0 1.5 1.5 0 1 0 3 0',
route:'M3 5h4c4 0 5 14 10 14h4l-3-3m3 3-3 3M3 19h4c1.5 0 2-1.5 3-3.5M14 8c1-2 2-3 3-3h4l-3-3m3 3-3 3',
chart:'M2 13h5l3-9 4 16 3-10 2 3h3',cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3',side:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M15 4v16',
search:'M17 10a7 7 0 1 0-14 0 7 7 0 1 0 14 0M15 15l6 6',filter:'M3 7h9m4 0h5M3 17h5m4 0h9M12 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M8 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
x:'M6 6l12 12M18 6 6 18',full:'M8 4H4v4M16 4h4v4M4 16v4h4m8 0h4v-4',exit:'M4 8h4V4m8 0v4h4M4 16h4v4m8 0v-4h4',pause:'M8 5v14M16 5v14',play:'M6 4v16l13-8z',minus:'M5 12h14',plus:'M5 12h14M12 5v14',
down:'M6 9l6 6 6-6',left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',check:'M4 12l5 5L20 6',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
atom:'M19 12a7 3.6 0 1 1-14 0 7 3.6 0 1 1 14 0M17 12a5 10 0 1 1-10 0 5 10 0 1 1 10 0',
rocket:'M7 13c1-5 6-10 14-10 0 8-5 13-10 14l-4-4zM7.5 11 3 10l4-4h4M13 16l1 5 4-4v-5M5 15c-2 1-2 4-2 6 2 0 5-1 6-3M17 9a2 2 0 1 0-4 0 2 2 0 1 0 4 0',
house:'M3 21V7l12-4v9M3 13l18-4v12zM7 9l4-1M7 21v-5l5-1v6M16 14v3',
antenna:'M12 9 7 21m5-12 5 12M9 17h6M6 2a9 9 0 0 0 0 13M18 2a9 9 0 0 1 0 13M9 5a5 5 0 0 0 0 7m6-7a5 5 0 0 1 0 7M13 8.5a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
car:'M3 12l3-6q.5-1 2-1h8q1.5 0 2 1l3 6v6H3v-6zM4 11h16M2 10h3m14 0h3M6 14h2m8 0h2M5 18v2h2v-2m10 0v2h2v-2',
plane:'M21 5c-1-1-2-1-4 .4L13 9 4 7 2 9l8 4-4 4-3-.2-1 1.2 4 2 2 2 1-1-.3-3 4.5-3.8 3.5 7 2-2-1.6-9 3.3-3q1.5-1.5.6-2.2z',
bot:'M5 7h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V9q0-2 2-2zM8 12v2m8-2v2m-6 3h4M12 7V4M13 3a1 1 0 1 0-2 0 1 1 0 1 0 2 0M1 12v4m22-4v4',
globe:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 4-6 16 0 20 6-4 6-16 0-20M4 6q8 4 16 0M4 18q8-4 16 0',
dna:'M5 2c0 12 14 8 14 20M19 2C19 14 5 10 5 22M6 5h12M8 8h8M6 19h12M8 16h8',
warehouse:'M2 21V8l10-5 10 5v13H2M6 21V10h12v11M6 14h12M6 17h12',
box:'M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
bug:'M6 10h12v5a6 6 0 0 1-12 0zM9 10V7a3 3 0 0 1 6 0v3M8 3l2 2m4 0 2-2M3 8l3 4m12 0 3-4M2 15h4m12 0h4M3 21l4-3m10 0 4 3M12 14v7',
data:'M4 6c0-4 16-4 16 0s-16 4-16 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',
doc:'M5 2h9l5 5v15H5zM14 2v6h5M8 12h7m-7 4h5',
cube:'M12 2 2 8l10 6 10-6zM2 12l10 6 10-6M2 16l10 6 10-6',
tool:'M21 7a6 6 0 0 1-8 7l-7 7a2 2 0 1 1-3-3l7-7a6 6 0 0 1 7-8l-4 4 4 4z',
flask:'M9 3h6m-5 0v7L3 20q0 1 2 1h14q2 0 2-1l-7-10V3M7 15h10',
rail:'M6 17V6q0-3 3-3h6q3 0 3 3v11H6M6 11h12M12 4v7M8 17l-3 4m11-4 3 4M9 14h.2m5.8 0h.2',
tire:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0M5 12h14M12 5v14M7 7l10 10m0-10L7 17',
bolt:'M14 2 4 14h7l-1 8 10-13h-7z'
}
function ico(name,size=20){
 let paths='<path d="'+icons[name]+'"/>'
 if(name==='atom')paths=[0,60,120].map(t=>'<ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate('+t+' 12 12)"/>').join('')+'<circle cx="12" cy="12" r=".95" fill="currentColor"/>'
 return '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="'+(name==='pause'?3.5:size>24?1.45:1.7)+'">'+paths+'</svg>'
}
