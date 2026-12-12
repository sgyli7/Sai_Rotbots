/** Build the public color plates from verified Blender renders, or verify a checkout.
 * No generated geometry, composited decals, or changes to the historical images.
 * The authoring pass requires the registered CAD workspace and rsvg-convert.
 */
import { strict as assert } from 'node:assert';
import { createHash } from 'node:crypto';
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const here = fileURLToPath(import.meta.url);
const root = fileURLToPath(new URL('../../', import.meta.url));
const robot = join(root, 'robots/goose_v0_2');
const run = join(root, 'artifacts/goose_v0_2/v03r3_graphic_20261212');
const prev = join(robot, 'images/v03r3_20261130');
const pub = join(robot, 'images/v03r3_graphic_20261212');
const evidence = join(robot, 'evidence/v03r3_graphic_20261212');
const config = join(robot, 'configs/goose_v03r3_graphic_finishes.json');
const renderer = join(root, 'scripts/models/render_goose_v03r3_graphic.py');
const read = p => JSON.parse(readFileSync(p, 'utf8'));
const hash = p => createHash('sha256').update(readFileSync(p)).digest('hex');
const cfg = read(config);
const base = read(join(root, cfg.base_receipt));
const themes = cfg.schemes;
const views = ['front','front_three_quarter','right_side','rear_three_quarter','left_inboard','underside'];
const poses = ['standing','single_foot_lifted','brooding_197mm'];
const fname = (id, pose = poses[0], view = views[1]) => [id,pose,view].join('__')+'.png';
const variants = themes.filter(t => t.id !== 'cream');
const expected = themes.flatMap(t => poses.flatMap(p => views.map(v => fname(t.id,p,v))));
const originals = Object.keys(base.assets).filter(k => /cream|brooding_triptych/.test(k));
const publicNames = [...variants.map(t => 'theme_'+t.id),'four_colorways_squad','flagship_poster','color_pose_matrix','finish_details']
    .map(x => 'goose_v03r3_'+x+'.png');
const receipt = join(evidence,'showcase_receipt.json');
const frames = new Map();

function verifyPng(path, dims) {
    const data = readFileSync(path);
    assert.equal(data.subarray(0,8).toString('hex'),'89504e470d0a1a0a',path);
    assert.deepEqual([data.readUInt32BE(16),data.readUInt32BE(20)],dims,path);
    assert.equal(data.subarray(-8,-4).toString(),'IEND',path);
}
function invariant() {
    assert.equal(base.render.geometry_sha256,cfg.geometry_sha256);
    assert.equal(hash(join(robot,'configs/microduck_four_colorways_005.json')),cfg.palette_005_sha256);
    assert.equal(originals.length,6);
    for (const name of originals) assert.equal(hash(join(prev,name)),base.assets[name],name);
    assert.deepEqual(themes.map(t => t.id),['harbor','graphite','cream','iris']);
    assert.equal(new Set(expected).size,72);
}
function verifyPaint(t,binding) {
    assert.equal(Object.keys(binding).length,63);
    for (const m of base.render.finish.affected_meshes) {
        assert.equal(binding[m.mesh].owner,m.owner);
        assert.equal(binding[m.mesh].paint,t.shell);
    }
    const mapped=[];
    for (const row of Object.values(binding)) {
        if (['torso_shell','shell'].includes(row.role)) {
            assert.ok([t.shell,t.crown,t.head].includes(row.paint) && row.paint !== '#F2E5CF');
            if (row.owner==='head_roll') {
                assert.equal(row.paint,t.head);
                assert.equal(row.texture,null,'The head must remain free of decals');
            }
        }
        if (row.role==='accent') {
            const shoe=row.owner.endsWith('ankle_roll');
            assert.equal(row.paint,shoe?t.foot:t.bill);
            assert.equal(row.texture,shoe?'shoe':null);
        }
        if (row.texture) mapped.push(row.texture);
    }
    assert.deepEqual(mapped.sort(),['body','cap','cap','shoe','shoe']);
}
function verify(reviewed) {
    const r = read(receipt);
    assert.equal(r.config_sha256,hash(config));
    assert.equal(r.renderer_sha256,hash(renderer));
    assert.equal(r.composer_sha256,hash(here));
    assert.equal(r.previous_receipt_sha256,hash(join(root,cfg.base_receipt)));
    assert.deepEqual(r.frozen_cad,base.frozen_cad);
    assert.equal(r.geometry_sha256,base.render.geometry_sha256);
    assert.equal(r.plan_sha256,cfg.registered_plan_sha256);
    assert.deepEqual(Object.keys(r.frames).sort(),[...expected].sort());
    assert.equal(new Set(Object.values(r.frames)).size,72);
    for(const t of variants) {
        verifyPaint(t,r.source_bindings[t.id]);
        assert.deepEqual(Object.keys(r.graphics[t.id]).sort(),['body','cap','shoe']);
        for (const [region,digests] of Object.entries(r.graphics[t.id])) {
            const path=join(robot,'source/v03r3_graphic_20261212',t.id,region+'.svg');
            assert.equal(hash(path),digests.svg,path);
            const art=readFileSync(path,'utf8');
            const labels=Array.from(art.matchAll(/<text\b[^>]*>([^<]*)<\/text>/g),m=>m[1]);
            assert.deepEqual(labels,region==='body'?['SAI','ROBOTICS','SAI','ROBOTICS']:[]);
        }
    }
    assert.deepEqual(Object.keys(r.inherited).sort(),[...originals].sort());
    for (const n of originals) assert.equal(r.inherited[n],base.assets[n]);
    assert.deepEqual(Object.keys(r.assets).sort(),[...publicNames].sort());
    for (const [name,info] of Object.entries(r.assets)) {
        const path=join(pub,name);
        assert.equal(hash(path),info.sha256,name);
        verifyPng(path,info.pixels);
    }
    for (const t of themes) {
        const n='goose_v03r3_theme_'+t.id+'.png';
        assert.equal(r.frames[fname(t.id)],t.id==='cream'?base.assets[n]:r.assets[n].sha256,n);
    }
    if(reviewed) {
        const review=read(join(evidence,'visual_review.json'));
        assert.equal(review.receipt_sha256,hash(receipt),'Re-review the changed images');
        assert.equal(review.verdict,'pass_for_studio_color_preview');
        const gate=read(join(robot,'design/delivery_review_gate.json'));
        for(const entry of gate.release_checks) assert.equal(review.checks[entry.id].verdict,'pass');
    }
    console.log('Verified 72 frame records, six inherited Warm Cream files, nine vector maps and seven published images.');
}
function collect() {
    const src = join(run,'studio_release');
    const fresh = read(join(src,'render.json'));
    assert.equal(fresh.config_sha256,hash(config));
    assert.equal(fresh.script_sha256,hash(renderer));
    assert.equal(fresh.mesh_sha256,cfg.geometry_sha256);
    assert.equal(fresh.plan_sha256,cfg.registered_plan_sha256);
    assert.deepEqual(fresh.sources,base.frozen_cad);
    assert.equal(fresh.engine,'EEVEE display device');
    assert.equal(fresh.width,1600);
    assert.equal(fresh.samples,64);
    assert.equal(fresh.images.length,54);
    for (const t of variants) {
        verifyPaint(t,fresh.themes[t.id].bindings);
        const maps=fresh.themes[t.id].vector_maps;
        assert.deepEqual(Object.keys(maps).sort(),['body','cap','shoe']);
        for (const [part,files] of Object.entries(maps)) {
            for (const extension of ['svg','png']) {
                assert.equal(hash(join(src,'graphics',t.id,part+'.'+extension)),files[extension]);
            }
        }
    }
    const add=(name,path,digest)=>{
        assert.ok(expected.includes(name)&&!frames.has(name),name);
        assert.equal(hash(path),digest,name);
        verifyPng(path,[1600,1600]);
        frames.set(name,path);
    };
    for (const img of fresh.images) add(img.name,join(src,img.name),img.sha256);
    const old = join(root,'.scratch/goose_r3_showcase_update/corrected_images');
    const oldManifest = join(old,'render_receipt.json');
    assert.equal(hash(oldManifest),base.render.receipt_sha256);
    const original = read(oldManifest);
    assert.equal(original.render_plan.sha256,fresh.plan_sha256);
    assert.equal(original.renderer.sha256,cfg.studio_sha256);
    for(const f of original.images.filter(f=>f.color==='cream')){
        const name=fname(f.color,f.pose,f.view);
        add(name,join(old,name),f.image.sha256);
    }
    assert.equal(frames.size,72);
    return fresh;
}

// The original 1:1 studio frames sit in a restrained print grid.
// Only the wide hero cell crops unused backdrop at the sides.
const black='#18212B', gray='#526171', paper='#F8F8F5';
const rect=(x,y,w,h,fill)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/>`;
const text=(x,y,size,word,weight=400,color=black,spacing=0,anchor='start') =>
    `<text x="${x}" y="${y}" font-family="Noto Sans" font-size="${size}" font-weight="${weight}" fill="${color}" letter-spacing="${spacing}" text-anchor="${anchor}">${word}</text>`;
function photo(id,x,y,w,h=w,pose,view){
    const src=readFileSync(frames.get(fname(id,pose,view))).toString('base64');
    return `<svg x="${x}" y="${y}" width="${w}" height="${h}" overflow="hidden"><image x="${(w-h)/2}" y="0" width="${h}" height="${h}" xlink:href="data:image/png;base64,${src}"/></svg>`;
}
function swatch(t,end,y,unit=47){
    const colors=t.id==='cream'?[t.shell,t.bill,t.sole]:[t.shell,t.stripe,t.bill];
    return colors.map((hex,i)=>rect(end-unit*(3-i),y,unit,unit*.46,hex)).join('');
}
function card(t,x,y,w) {
    return text(x,y,48,t.name,700,black,-1)+swatch(t,x+w,y-29,52)+text(x,y+47,30,t.pair,400,gray);
}
function lineup(){
    return themes.map((t,i)=>{
        const x=i*800;
        return photo(t.id,x,0,800)+rect(x,800,800,7,t.shell)+card(t,x+42,887,716);
    }).join('');
}
function details(){
    const views=[
        ['harbor','front_three_quarter',994,220,'Head and bill'],
        ['iris','right_side',543,662,'Tail lettering'],
        ['graphite','right_side',888,1398,'Heel and sole']
    ];
    return views.map(([id,view,cx,cy,tag],i)=>{
        const src=readFileSync(frames.get(fname(id,'standing',view))).toString('base64');
        const x=i*640;
        return `<svg x="${x}" y="0" width="636" height="398" overflow="hidden"><image x="${318-cx}" y="${199-cy}" width="1600" height="1600" xlink:href="data:image/png;base64,${src}"/></svg>`+
            text(x+26,453,30,tag,700);
    }).join('');
}
function matrix(){
    let result=text(42,78,56,'Goose V0.3R3',700,black,-1)+
        text(3150,72,32,'Standing   /   Single-foot support   /   Flat-foot brooding',400,gray,0,'end');
    for (const [i,t] of themes.entries()) {
        const x=800*i;
        result+=text(x+42,178,42,t.name,700)+swatch(t,x+756,151)+rect(x,215,800,8,t.shell);
        for(const [j,p] of poses.entries()) result+=photo(t.id,x,223+j*808,800,800,p);
    }
    return result;
}
function poster() {
    let v=text(72,174,157,'Goose',700,black,-7)+text(603,172,80,'V0.3R3',400,gray,-2);
    const numbers=[['280 mm','HIP STANCE'],['16.348 kg','NOMINAL MASS'],['18','ACTIVE JOINTS'],['197 mm','BROODING DROP']];
    numbers.forEach(([n,tag],i)=>{
        const x=1876+i*488;
        v+=rect(x-34,81,2,111,'#C6C9CC')+text(x,106,27,tag,700,gray,2.1)+text(x,186,68,n,700,black,-2);
    });
    v+=photo('cream',72,266,1458,1552)+card(themes[2],72,1892,1458);
    variants.forEach((t,i)=>{
        const x=1588+740*i;
        v+=photo(t.id,x,266,700)+card(t,x,1034,700);
    });
    const sequence=[
        ['Single-foot support','54 mm of right-foot clearance',poses[1],views[1]],
        ['Flat-foot brooding','Both soles on the ground',poses[2],views[1]],
        ['Rear view','Flat-foot brooding',poses[2],views[3]]
    ];
    sequence.forEach(([title,note,pose,view],i)=>{
        const x=1588+740*i;
        v+=photo('cream',x,1118,700,700,pose,view)+text(x,1892,46,title,700,black,-1)+text(x,1939,30,note,400,gray);
    });
    return v+rect(0,2010,3840,150,black)+text(72,2101,39,'Goose   /   Studio colorways',700,'#F9FAFC')+
        text(3768,2101,36,'Digital prototype     ·     Hardware validation pending',400,'#DFE4E9',0,'end');
}
function build(){
    const render=collect();
    mkdirSync(pub,{recursive:true});
    mkdirSync(evidence,{recursive:true});
    const assets={};
    function record(name,pixels){
        const path=join(pub,name);
        verifyPng(path,pixels);
        assets[name]={sha256:hash(path),pixels};
    }
    for (const t of variants) {
        const dest=join(robot,'source/v03r3_graphic_20261212',t.id);
        mkdirSync(dest,{recursive:true});
        for (const part of Object.keys(render.themes[t.id].vector_maps)) {
            copyFileSync(join(run,'studio_release/graphics',t.id,part+'.svg'),join(dest,part+'.svg'));
        }
        const name='goose_v03r3_theme_'+t.id+'.png';
        copyFileSync(frames.get(fname(t.id)),join(pub,name));
        record(name,[1600,1600]);
    }
    for (const [id,w,h,style] of [
        ['four_colorways_squad',3200,990,lineup],
        ['flagship_poster',3840,2160,poster],
        ['color_pose_matrix',3200,2639,matrix],
        ['finish_details',1916,484,details],
    ]) {
        const name='goose_v03r3_'+id+'.png';
        const svg=`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${w}" height="${h}">${rect(0,0,w,h,paper)}${style()}</svg>`;
        execFileSync(process.env.RSVG_CONVERT || 'rsvg-convert',['--unlimited','-o',join(pub,name)],{input:svg});
        record(name,[w,h]);
    }
    const data={
        scope:cfg.scope, frozen_cad:base.frozen_cad, geometry_sha256:render.mesh_sha256,
        plan_sha256:render.plan_sha256,config_sha256:render.config_sha256,
        previous_receipt_sha256:hash(join(root,cfg.base_receipt)),
        renderer_sha256:render.script_sha256,composer_sha256:hash(here),
        engine:render.engine,blender:render.blender,samples:render.samples,pixels:[1600,1600],
        native_poses:poses,views,rendered:54,inherited_frames:18,
        inherited:Object.fromEntries(originals.map(k=>[k,base.assets[k]])),
        assets,frames:Object.fromEntries([...frames].map(([n,p])=>[n,hash(p)])),
        source_bindings:Object.fromEntries(variants.map(t=>[t.id,render.themes[t.id].bindings])),
        graphics:Object.fromEntries(variants.map(t=>[t.id,render.themes[t.id].vector_maps])),
        physical_evt:'held', training_release_changed:false,
    };
    writeFileSync(receipt,JSON.stringify(data,null,2)+'\n');
}
invariant();
if (process.argv[2]==='--build') build();
else assert.equal(process.argv[2],'--verify','Use --verify or --build');
verify(process.argv[2]==='--verify');
