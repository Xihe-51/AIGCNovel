// TEMPLATE. import_materials.py chooses a colour, relief, AO or grass layer.
float3 n = normalize(cross(ddy(P),ddx(P)));
n = dot(n,ViewDir) >= 0. ? n : -n;
float3 w = n*n;
w *= w;
w /= max(.0001, w.x + w.y + w.z);
float3 p = P * (LAYER_KIND==3 ? float3(.0017,.0017,.002) : float3(.00317,.00317,.00461));
float3 a = Texture2DSample(LayerTex,LayerTexSampler,p.yz).rgb;
float3 b = Texture2DSample(LayerTex,LayerTexSampler,p.xz).rgb;
float3 c = Texture2DSample(LayerTex,LayerTexSampler,p.xy).rgb;
float3 mix3 = a*w.x + b*w.y + c*w.z;
if (LAYER_KIND==1)
{
    float2 dx=a.rg*2.-1., dy=b.rg*2.-1., dz=c.rg*2.-1.;
    float3 slope=w.x*float3(0.,dx)+w.y*float3(dy.x,0.,dy.y)+w.z*float3(dz,0.);
    return normalize(n+.34*(slope-dot(n,slope)*n));
}
if (LAYER_KIND==2) return float3(0.,0.,clamp(.27+mix3.b*.73,.56,1.));
if (LAYER_KIND==3)
{
    float green=saturate(.53+.26*sin(.0025*P.x)+.31*cos(.0041*P.y+.002*P.z));
    float3 shade=lerp(float3(.514,.65,.631),float3(.978,.948,.85),green);
    return mix3*shade*lerp(float3(.49,.53,.72),1.,smoothstep(.04,.70,n.z));
}
float tide=smoothstep(-54.,100.,P.z+8.*sin(P.y*.049+P.x*.05));
float stratum=saturate(.49+.21*sin(P.x*.006+P.y*.003-.009*P.z)+.13*sin(P.z*.061));
float3 stone=lerp(float3(.43,.473,.574),float3(.786,.742,.728),stratum);
float wet=saturate(tide+.12*(mix3.r-.437));
float3 base=lerp(mix3,float3(.476,.461,.446),.37)*stone*lerp(float3(.31,.45,.565),1.,wet);
float soil = sin(.021*P.x+.012*P.z)+cos(.035*P.y-.024*P.z);
float blanket = smoothstep(.46,.983,n.z+.124*soil+.265*(mix3.g-.45));
blanket *= smoothstep(49.,224.,P.z+39.*soil);
float3 moss = lerp(float3(.088,.127,.052),float3(.307,.463,.137),saturate(stratum+.159*soil));
return lerp(base, moss*(.67+.68*mix3.g), .87*blanket);
