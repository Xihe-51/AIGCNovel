// Camera-independent wavelets. The water plane has no distance field of its
// own, so nearest opaque distance follows breakwaters, islets and rock shelves.
float2 p = P.xy*.01;
float tide = .16*sin(.71*T+dot(p,float2(.63,.37)))+.095*sin(.49*T-.786*p.x+.21*p.y);
float2 st = p*float2(.73,1.25)+float2(-.25*T,.15*T);
float noise=0., weight=.55;
[unroll]
for (int i=0; i<4; i++)
{
    float2 q=floor(st);
    float2 f=frac(st);
    f=f*f*(3.-2.*f);
    float4 h=frac((q.x+float4(0.,1.,0.,1.))*.1031+(q.y+float4(0.,0.,1.,1.))*.0763);
    h*=h+33.33;
    h=frac((h+h)*h);
    noise+=weight*lerp(lerp(h.x,h.y,f.x),lerp(h.z,h.w,f.x),f.y);
    st=1.94*float2(.763*st.x+.647*st.y,.763*st.y-.647*st.x)+float2(12.4+T*.11,-3.4);
    weight*=.49;
}
float bank = abs(ShoreCm)*.01;
float swash = .29 + tide + .22*noise;
float white = 1.-smoothstep(.015,.071+.18*noise,abs(bank-swash));
float foam = saturate(.72*white + .49*(1.-smoothstep(.0,.36,bank))+
                       .3*(1.-smoothstep(.07,.14,abs(bank-swash-.35))));
foam *= smoothstep(.18,.86,noise);
float3 deep = lerp(float3(.56,.64,.79),float3(1.07,1.05,1.),noise)*TintIn;
float3 shallow = lerp(float3(.045,.235,.329),float3(.117,.389,.5),noise);
float3 water = lerp(shallow,deep,smoothstep(.47,5.61,bank+tide+noise*.83));
return lerp(water,float3(.76,.95,1.05),foam);
