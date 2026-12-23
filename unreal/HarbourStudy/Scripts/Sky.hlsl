// A low bank of painted cumulus and a few high wisps. Ray is in world space.
float3 d = normalize(-ViewDir);
float altitude = saturate(d.z);
float3 low = lerp(float3(.515,1.165,2.38),float3(.87,.290,.333),Dusk);
float3 high = lerp(float3(.032,.27,1.09),float3(.078,.063,.337),Dusk);
float3 sky = lerp(low, high, pow(saturate(altitude * 1.48), .55));
float2 sun = normalize(lerp(float2(.91,.407),float2(-.78,-.62),Dusk));
float f = saturate(dot(d,normalize(float3(sun,lerp(.925,.15,Dusk)))));
sky += (float3(1.2,.72,.39)*Dusk+.18)*pow(f,7.);
sky += (float3(3.,1.9,1.17)+2.*Dusk)*smoothstep(.9995,.99982,f);

float2 st = 2.76*d.xy / (max(d.z,0.)+.235);
st.x += T*.014;
st.y -= T*.006;
float n = 0.;
float a = .55;
[unroll]
for (int k=0; k<5; k++)
{
    float2 q = floor(st);
    float2 p = frac(st);
    p = p*p*(3.-2.*p);
    float4 vx = q.x + float4(0.,1.,0.,1.);
    float4 vy = q.y + float4(0.,0.,1.,1.);
    float4 h = frac(vx*.1031 + vy*.0747);
    h *= h + 33.33;
    h = frac((h+h)*h);
    n += a*lerp(lerp(h.x,h.y,p.x),lerp(h.z,h.w,p.x),p.y);
    st = float2(1.72*st.x-1.09*st.y,1.09*st.x+1.72*st.y) + float2(8.5,-13.);
    a *= .49;
}
float body = smoothstep(.523,.568,n-.068*altitude);
float rim = smoothstep(.472,.54,n) - smoothstep(.55,.604,n);
float3 shade = lerp(float3(.954,1.39,1.87), float3(.279,.203,.458), Dusk);
float3 white = lerp(float3(2.85,2.93,3.49), float3(1.07,.426,.416), Dusk);
float3 clouds = lerp(shade,white,saturate((n-.49)*3.57+.13+f*.32)) + rim*.314*white;
float band = smoothstep(.013,.136,d.z) * (1.-smoothstep(.73, .98,d.z));
sky = lerp(sky,clouds,band*saturate(.93*body + .41*rim));
return sky * lerp(.787,.775,Dusk);
