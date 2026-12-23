// Each of the six vertices of a petal shares the same phase and speed.
// UV2 is the XY offset from its hinge. Tilt and roll animate rigid corners.
float s = Meta.x;
float w = Meta.y;
float p = frac(s + T*(.062 + .036*w));
float ang = s*39.2+T*(1.55+w);
float b = .73*sin(ang*1.17) + .97;
float size = smoothstep(0.,.055,p)*(1.-smoothstep(.916,1.,p));
float u = Corner.x*cos(b) - Corner.y*sin(b);
float v = Corner.y*cos(b) + Corner.x*sin(b);
float3 corner = float3(u*cos(ang),u*sin(ang),v);
float3 spin = size*corner - float3(Corner.x,0.,Corner.y);
float3 drift = float3(-60.+155.*p + 36.*sin(ang*.82),
                      -50.+80.*p+47.*cos(ang*.69), 324.-636.*p + 6.*sin(ang));
return drift + spin;
