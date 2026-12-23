// The authored veil runs down from V=1 at the lip to V=0 at the rocks.
// The horizontal part of the river uses V>1. Keep phase continuous there.
float v = 1.-UV.y;
float drift = v - 1.33*T;
float lane = UV.x + .011*sin(6.14*drift+UV.x*9.) + .007*sin(UV.x*18.7+T*2.1);
float3 n = 0.;
[unroll]
for (int k=0; k<3; ++k)
{
    float2 st=float2(lane*4.3*pow(3.71,k),drift*1.38*pow(1.89,k));
    float2 q=floor(st);
    float2 p=frac(st);
    p=p*p*(3.-2.*p);
    float4 b=q.x+float4(0.,1.,0.,1.);
    float4 c=q.y+float4(0.,0.,1.,1.);
    float4 h = frac(b*.1031+c*.0729);
    h *= h + 33.33;
    h = frac((h+h)*h);
    n[k] = lerp(lerp(h.x,h.y,p.x),lerp(h.z,h.w,p.x),p.y);
}
float foam=smoothstep(.66,1.02,v+.19*(n.x-.53)+.043*(n.z-.5));
float lip=1.-smoothstep(.015,.082,abs(v+.039*n.y-.026));
float lace=smoothstep(.43,.83,dot(n,float3(.29,.49,.22)));
float sparkle=smoothstep(.83,.96,n.z)*smoothstep(.32,.73,n.y);
sparkle*=1.-smoothstep(.009,.03,fwidth(UV.x));
float3 base=lerp(float3(.018,.166,.211),float3(.14,.47,.49),n.x);
base=lerp(base,float3(.444,.79,.85),lace);
return lerp(base,float3(.87,.975,1.),saturate(.76*foam+.33*lip+.68*lace*lace+.36*sparkle));
