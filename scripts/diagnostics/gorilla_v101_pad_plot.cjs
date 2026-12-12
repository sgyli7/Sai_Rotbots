// Orthogonal section of the original fitted arm. All strokes refer to the unposed native part.
const fs=require('fs'),path=require('path'),sharp=require('sharp');
const d=path.resolve('artifacts/gorilla_v0_2/v10_1/field/pad'),read=p=>JSON.parse(fs.readFileSync(path.join(d,p+'.json')));
const pad=read('R'),other=read('L'),rows=pad.longitudinal_samples;
const x=u=>94+(u+72)*8.55,y=t=>226+8.55*t;
function poly(f,g){return rows.map(r=>x(r[0])+','+y(f(r))).concat([...rows].reverse().map(r=>x(r[0])+','+y(g(r)))).join(' ')}
const grid=[0,5,10,15,20,25].map(j=>'<path d="M66 '+y(j)+'H1350" stroke="#babcb5"/><text x="23" y="'+(y(j)+6)+'" font-size="16">'+j+'</text>').join('')
const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="728" viewBox="0 0 1440 728">
<rect width="1440" height="728" fill="#eeefea"/>
<g font-family="Noto Sans CJK SC, sans-serif" fill="#161c1a"><rect width="1440" height="94" fill="#141818"/>
<text x="54" y="59" font-family="DejaVu Sans" font-size="30" fill="#bdf238" font-weight="800">GORILLA</text><text x="279" y="59" fill="white" font-size="26">抱箱垫　/　右前臂纵剖</text>
<text x="1371" y="55" font-size="16" text-anchor="end" fill="#bdf238">10.1   ·   CAD   /   原生曲面射线</text>
<text x="70" y="145" font-size="20">← 腕侧</text><text x="1350" y="145" text-anchor="end" font-size="20">肘侧 →</text>
<g font-size="19"><rect x="364" y="127" width="24" height="20" fill="#212625"/><text x="404" y="144">橡胶垫</text><rect x="542" y="127" width="24" height="20" fill="white" stroke="#888"/><text x="580" y="144">前臂主骨</text><rect x="760" y="127" width="24" height="20" fill="#ffb02a"/><text x="800" y="144">背面离缝</text></g>
${grid}
<clipPath id="window"><rect width="1430" height="438"/></clipPath><polygon clip-path="url(#window)" points="${poly(r=>r[2][0],r=>r[2][1])}" fill="white" stroke="#777e7a" stroke-width="2"/>
<polygon points="${poly(r=>r[1][1],r=>r[2][0])}" fill="#ffb02a"/>
<polygon points="${poly(r=>r[1][0],r=>r[1][1])}" fill="#212625"/>
<text x="704" y="276" text-anchor="middle" fill="white" font-size="23">朝箱体的接触面</text>
<path d="M${x(0)} ${y(11)} V478 H530" stroke="#63716d" stroke-width="1.8" fill="none"/>
<text x="520" y="485" text-anchor="end" font-size="19">中点贴合　厚约 10.98 mm</text>
<path d="M${x(72)} ${y(13.5)} L1280 459 H1160" stroke="#a46300" stroke-width="1.8" fill="none"/>
<text x="1147" text-anchor="end" y="466" fill="#915200" font-size="19">距中心 72 mm 处　间隙 8.51 mm</text>
<text x="65" y="556" font-size="23" font-weight="bold">CAD 无实体交叠　/　两端局部悬出</text>
<text x="65" y="599" font-size="19">沿接触面法线取样，左右各 2,117 点。各有 1,256 点贴合、861 点留空，未检出负间隙。图示中心线每 2 mm 取样。</text>
<text x="65" y="636" font-size="19">轻量预览保留接触区原网格后，右侧交体从 6.51 降至 0.014 mm³，左侧约 0.015 mm³。未模拟橡胶形变和粘接层。</text>
<text x="64" y="695" font-size="16" fill="#65716a">单位 mm　·　两轴同比　·　骨壁显示至 25 mm 深度　·　贴合按 0.001 mm 诊断阈值统计</text>
</g></svg>`
fs.writeFileSync(d+'/section.svg',svg);sharp(Buffer.from(svg)).png().toFile(d+'/section.png')
