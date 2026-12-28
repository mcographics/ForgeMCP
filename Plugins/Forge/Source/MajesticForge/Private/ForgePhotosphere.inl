// Fixed editor recipe. No shader source or paths supplied by callers.
static bool AddPhotosphere(UMaterial* Mat, UMaterialExpression* BlackBody,
    TArray<UMaterialExpression*>& Added, JArray& Info)
{
    auto NewNode = [&](UClass* Type, int X, int Y)
    {
        auto* Node = UMaterialEditingLibrary::CreateMaterialExpression(Mat, Type, X, Y);
        if (Node)
        {
            Node->SetFlags(RF_Transactional);
            Node->Modify();
            Added.Add(Node);
            auto Entry = MakeShared<FJsonObject>();
            Entry->SetStringField(TEXT("id"), Node->GetName());
            Entry->SetStringField(TEXT("node_id"), Id(Node));
            Info.Add(MakeShared<FJsonValueObject>(Entry));
        }
        return Node;
    };
    auto* Shader = Cast<UMaterialExpressionCustom>(NewNode(UMaterialExpressionCustom::StaticClass(), -400,-1400));
    if (!Shader) return false;
    Shader->Code = UTF8_TO_TCHAR(R"SOLAR(
// Solar continuum, exposed for a filtered white-light view.
// Unit normals keep the same granule scale on the authoring mesh and sky disc.
struct SolarField
{
    float2 hash(float2 p)
    {
        float3 q=frac(p.xyx*float3(.1031,.1030,.0973));
        q+=dot(q,q.yzx+33.33);
        return frac((q.xx+q.yz)*q.zy);
    }
    float noise(float2 p)
    {
        float2 i=floor(p), f=frac(p);
        f=f*f*(3.-2.*f);
        return lerp(lerp(hash(i).x,hash(i+float2(1,0)).x,f.x),
                    lerp(hash(i+float2(0,1)).x,hash(i+1.).x,f.x),f.y);
    }
    float cells(float2 p,float t)
    {
        float2 i=floor(p), f=frac(p);
        float d=8., second=8., heat=.5;
        [unroll] for(int y=-1;y<=1;y++)
        [unroll] for(int x=-1;x<=1;x++)
        {
            float2 k=float2(x,y), h=hash(i+k);
            float2 r=k+.5+.38*sin(6.283185*h+t)-f;
            float v=dot(r,r);
            if(v<d){second=d;d=v;heat=h.x;}else second=min(second,v);
        }
        float lane=1.-smoothstep(.015,.19,sqrt(second)-sqrt(d));
        return .23-.82*lane-.32*d+.36*(heat-.5);
    }
    float spot(float3 N,float lon,float lat,float size,float pix,float rough)
    {
        float3 axis=float3(cos(lon)*cos(lat),sin(lon)*cos(lat),sin(lat));
        float3 east=float3(-sin(lon),cos(lon),0.);
        float2 p=float2(dot(N,east),dot(N,cross(axis,east)))/size;
        float d=length(N-axis)/size;
        if(d>1.5 || pix>size*2.)return 0.;
        float a=atan2(p.y,p.x+.00001);
        d*=1.+.10*sin(3.*a)+.055*cos(7.*a)+.16*rough;
        float edge=max(.055,pix/size);
        float filaments=(noise(normalize(p+.00001)*38.+d*3.)-.5)*(1.-smoothstep(.01,.14,edge));
        float penumbra=(.38+.34*filaments)*(1.-smoothstep(.91-edge,1.05+edge,d));
        float core=1.-smoothstep(.47-edge,.56+edge,d);
        return lerp(penumbra,.85+.06*rough,core)*(1.-smoothstep(.8,2.,edge));
    }
};
SolarField sf;
float3 N=normalize(MeshNormal);
float mu=saturate(dot(N,EyeDir));
if(AngularRatio>0.)
{
    float3 ray=normalize(RayOrigin+UV.x*RayAcross+UV.y*RayDown);
    float b=dot(ray,SolCentre);
    float3 offset=(ray*b-SolCentre)/max(AngularRatio,.000001);
    float disc=1.-dot(offset,offset);
    clip(min(b,disc));
    mu=sqrt(saturate(disc));
    N=normalize(offset-mu*ray);
}
// NASA J2000 pole RA 286.13 deg, Dec 63.87 deg. COSMOS mirrors equatorial Y.
float3 pole=normalize(float3(.12235,.42307,.89780));
float3 X=normalize(cross(float3(0,1,0),pole)), Y=cross(pole,X);
float3 P=float3(dot(N,X),dot(N,Y),dot(N,pole));
float px=max(1.e-7,max(length(ddx(P)),length(ddy(P))));
float s2=P.z*P.z;
float phase=radians((14.37-2.33*s2-1.56*s2*s2)*SolarDays);
float2 cs=float2(cos(phase),sin(phase));
P.xy=float2(dot(P.xy,float2(cs.x,-cs.y)),dot(P.xy,cs.yx));
// Three overlapping tangential projections avoid UV seams and polar stretching.
float3 weights=pow(abs(P),float3(8.,8.,8.));
weights/=max(.001,weights.x+weights.y+weights.z);
float t=(AngularRatio>0. ? SolarDays*86400. : ClockSeconds)*.009;
float fine=0., medium=0., coarse=0.;
[unroll] for(int i=0;i<3;i++)
{
    if(weights[i]<.003)continue;
    float2 q=(i==0 ? P.yz : i==1 ? P.zx : P.xy);
    float2 warp=float2(sf.noise(q*53.),sf.noise(q*67.+13.))-.5;
    coarse+=weights[i]*(sf.noise(q*28.+warp)-.5);
    medium+=weights[i]*(sf.noise(q*165.+warp)-.5);
    if(px<.003)
    {
        float2 g=q*695.7+warp*.9;
        g+=.26*float2(sf.noise(g*2.),sf.noise(g*2.+10.));
        fine+=weights[i]*(sf.cells(g,t)+.17*(sf.noise(g*4.)-.5));
    }
}
float textureGain=1.+Detail*(.045*coarse*(1.-smoothstep(.012,.04,px))
    +.113*medium*(1.-smoothstep(.002,.009,px))+.37*fine*(1.-smoothstep(.00065,.003,px)));
float spots=sf.spot(P,2.79,.25,.023,px,medium);
spots=max(spots,sf.spot(P,2.845,.266,.012,px,medium));
spots=max(spots,sf.spot(P,2.821,.243,.006,px,medium));
spots=max(spots,sf.spot(P,-2.32,-.21,.016,px,medium));
spots=max(spots,sf.spot(P,-2.28,-.232,.008,px,medium));
spots=max(spots,sf.spot(P,.51,-.39,.021,px,medium));
spots=max(spots,sf.spot(P,.47,-.36,.011,px,medium));
spots=max(spots,sf.spot(P,-.35,.182,.012,px,medium));
float limb=1.-saturate(Limb)*(1.-mu);
float3 color=SolarRGB/max(.00001,max(SolarRGB.x,max(SolarRGB.y,SolarRGB.z)));
float dark=saturate(Activity)*spots;
color*=lerp(float3(1,1,1),float3(1,.76,.55),dark);
return max(0.,Exposure)*color*limb*max(.15,textureGain)*(1.-dark);

)SOLAR");
    Shader->Description = TEXT("Visible photosphere v1");
    Shader->OutputType = CMOT_Float3;
    Shader->Inputs.Reset();
    auto Connect = [&](const TCHAR* Name, UMaterialExpression* Node)
    {
        if (!Node) return false;
        auto& Port = Shader->Inputs.AddDefaulted_GetRef();
        Port.InputName = FName(Name);
        Port.Input.Connect(0,Node);
        return Port.Input.Expression == Node;
    };
    if (!Connect(TEXT("SolarRGB"),BlackBody) ||
        !Connect(TEXT("MeshNormal"),NewNode(UMaterialExpressionPixelNormalWS::StaticClass(),-850,-2100)) ||
        !Connect(TEXT("EyeDir"),NewNode(UMaterialExpressionCameraVectorWS::StaticClass(),-850,-1950)) ||
        !Connect(TEXT("UV"),NewNode(UMaterialExpressionTextureCoordinate::StaticClass(),-850,-1800)) ||
        !Connect(TEXT("ClockSeconds"),NewNode(UMaterialExpressionTime::StaticClass(),-850,-1650))) return false;
    const TCHAR* Names[] = {TEXT("Exposure"),TEXT("Limb"),TEXT("Detail"),TEXT("Activity"),TEXT("SolarDays"),TEXT("AngularRatio")};
    const float Defaults[] = {.94f,.6f,1.f,1.f,0.f,0.f};
    for (int i=0;i<6;++i)
    {
        auto* Param = Cast<UMaterialExpressionScalarParameter>(NewNode(UMaterialExpressionScalarParameter::StaticClass(),-850,-1450+i*180));
        if (!Param) return false;
        Param->ParameterName = FName(Names[i]);
        Param->DefaultValue = Defaults[i];
        Param->Group = FName(i<4 ? TEXT("Photosphere") : TEXT("Runtime projection"));
        if (!Connect(Names[i],Param)) return false;
    }
    int Row=0;
    for (const TCHAR* Name : {TEXT("SolCentre"),TEXT("RayOrigin"),TEXT("RayAcross"),TEXT("RayDown")})
    {
        auto* Param = Cast<UMaterialExpressionVectorParameter>(NewNode(UMaterialExpressionVectorParameter::StaticClass(),-1350,-1500+Row++*260));
        if (!Param) return false;
        Param->ParameterName = FName(Name);
        Param->Group = FName(TEXT("Runtime projection"));
        if (!Connect(Name,Param)) return false;
    }
    return UMaterialEditingLibrary::ConnectMaterialProperty(Shader,TEXT(""),MP_EmissiveColor)
        && Mat->GetExpressionInputForProperty(MP_EmissiveColor)->Expression == Shader;
}

