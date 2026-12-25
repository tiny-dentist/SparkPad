/* Standalone x64 DualSense probe. Uses the local pad DLL without starting the game.
 * Public ABI references: WujekFoliarz/duaLib, MasonLeeBack/libscepad_windows_sdk. */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <functiondiscoverykeys_devpkey.h>
#include <math.h>
#include <xinput.h>
#define DIRECTINPUT_VERSION 0x0800
#include <dinput.h>
#include "pnp.h"

/* Simulate games polling XInput before starting their PlayStation backend. */
static int slots(const char *phase) {
    static DWORD (WINAPI *get)(DWORD, XINPUT_STATE *);
    if(!get){
        HMODULE dll=LoadLibraryW(L"xinput1_4.dll");
        if(dll) get=(void*)GetProcAddress(dll,"XInputGetState");
        if(!get){ puts("XInput unavailable"); return -1; }
    }
    XINPUT_STATE xs={0};
    int mask=0;
    for(int poll=0;poll<10;poll++){
        mask=0;
        for(int i=0;i<XUSER_MAX_COUNT;i++)
            if(get(i,&xs)==ERROR_SUCCESS) mask|=(1<<i);
        Sleep(30);
    }
    printf("XInput slot mask %s: 0x%x\n",phase,mask);
    return mask;
}


/* Read the same public Steam Input slot mapping and XInput 9.1.0 state
 * that games can query. Do not request a Steam restart or launch any app. */
static int identity(const char *pad_path, int buttons) {
    char api_path[2048];
    snprintf(api_path,sizeof api_path,"%s",pad_path);
    char *base=strrchr(api_path,92);
    if(!base || sizeof(api_path)-(base-api_path)<18)return 12;
    strcpy(base+1,"steam_api64.dll");
    HMODULE lib=LoadLibraryA(api_path);
    if(!lib){printf("Steam API load error %lu\n",GetLastError());return 12;}
#define STEAM_FN(ret,name,...) ret (*name)(__VA_ARGS__)=(void*)GetProcAddress(lib,#name); if(!name){puts("Missing " #name);return 12;}
    STEAM_FN(int,SteamAPI_ISteamClient_CreateSteamPipe,void*)
    STEAM_FN(int,SteamAPI_ISteamClient_ConnectToGlobalUser,void*,int)
    STEAM_FN(void*,SteamAPI_ISteamClient_GetISteamInput,void*,int,int,const char*)
    STEAM_FN(void,SteamAPI_ISteamClient_ReleaseUser,void*,int,int)
    STEAM_FN(unsigned char,SteamAPI_ISteamClient_BReleaseSteamPipe,void*,int)
    STEAM_FN(unsigned char,SteamAPI_ISteamInput_Init,void*,unsigned char)
    STEAM_FN(void,SteamAPI_ISteamInput_RunFrame,void*,unsigned char)
    STEAM_FN(int,SteamAPI_ISteamInput_GetConnectedControllers,void*,UINT64*)
    STEAM_FN(int,SteamAPI_ISteamInput_GetGamepadIndexForController,void*,UINT64)
    STEAM_FN(UINT64,SteamAPI_ISteamInput_GetControllerForGamepadIndex,void*,int)
    STEAM_FN(int,SteamAPI_ISteamInput_GetInputTypeForHandle,void*,UINT64)
    STEAM_FN(unsigned char,SteamAPI_ISteamInput_Shutdown,void*)
#undef STEAM_FN
    /* This diagnostic has no game AppID. Ask the running client for the
     * Input interface only and release its pipe when the check ends. */
    HMODULE transport=LoadLibraryW(L"lsteamclient.dll");
    void *(*create)(const char*,int*)=transport?(void*)GetProcAddress(transport,"CreateInterface"):NULL;
    int code=0;
    void *client=create?create("SteamClient021",&code):NULL;
    if(!client){printf("SteamClient021 unavailable %d\n",code); return 13;}
    int pipe=SteamAPI_ISteamClient_CreateSteamPipe(client);
    if(!pipe){ puts("No client pipe");return 13; }
    int user=SteamAPI_ISteamClient_ConnectToGlobalUser(client,pipe);
    void *input=user?SteamAPI_ISteamClient_GetISteamInput(client,user,pipe,"SteamInput006"):NULL;
    int result=14;
    if(!input || !SteamAPI_ISteamInput_Init(input,1)){
        printf("Steam Input unavailable, connected=%d interface=%d\n",user!=0,input!=NULL);
        goto cleanup;
    }
    slots("while Steam Input is open");
    UINT64 handles[16]={0};
    int n=0;
    for(int j=0;j<40;j++){
        SteamAPI_ISteamInput_RunFrame(input,0);
        n=SteamAPI_ISteamInput_GetConnectedControllers(input,handles);
        Sleep(25);
    }
    UINT64 h=SteamAPI_ISteamInput_GetControllerForGamepadIndex(input,0);
    int index=n>0?SteamAPI_ISteamInput_GetGamepadIndexForController(input,handles[0]):-1;
    int type=n>0?SteamAPI_ISteamInput_GetInputTypeForHandle(input,handles[0]):0;
    if(!n) puts("No Steam handle. Using diagnostic index -1.");
    printf("Steam Input count=%d slot=%d type=%d roundtrip=%d\n",n,index,type,h!=0 && h==handles[0]);
    HMODULE x=LoadLibraryW(L"xinput9_1_0.dll");
    DWORD (WINAPI *get)(DWORD,XINPUT_STATE*)=x?(void*)GetProcAddress(x,"XInputGetState"):NULL;
    XINPUT_STATE xs={0};
    DWORD hr=get?get((DWORD)index,&xs):ERROR_PROC_NOT_FOUND;
    printf("XInput 9.1.0 state at returned slot = %lu\n",hr);
    result=n==1 && h && h==handles[0] && index==0 && hr==ERROR_SUCCESS?0:15;
    if(!result && buttons) {
        puts("Ready for Cross and left stick on the Steam-reported slot.");
        DWORD start=GetTickCount();
        int cross=0,stick=0;
        while(GetTickCount()-start<90000 && (!cross || !stick)){
            SteamAPI_ISteamInput_RunFrame(input,0);
            if(get((DWORD)index,&xs)!=ERROR_SUCCESS){result=16;break;}
            if(xs.Gamepad.wButtons & XINPUT_GAMEPAD_A)cross=1;
            if(abs(xs.Gamepad.sThumbLX)>15000 || abs(xs.Gamepad.sThumbLY)>15000)stick=1;
            Sleep(8);
        }
        printf("Steam-reported slot %d, Cross=%d, left stick=%d\n",index,cross,stick);
        if(!result && (!cross || !stick))result=17;
    }
    SteamAPI_ISteamInput_Shutdown(input);
cleanup:
    if(user)SteamAPI_ISteamClient_ReleaseUser(client,pipe,user);
    SteamAPI_ISteamClient_BReleaseSteamPipe(client,pipe);
    return result;
}

/* Some games poll DirectInput even when they use XInput or a Sony API. */
struct joystick {
    DWORD vidpid;
    IDirectInput8A *api;
    IDirectInputDevice8A *dev;
};

static BOOL CALLBACK find_pad(const DIDEVICEINSTANCEA *d, void *arg){
    struct joystick *joy=arg;
    if(d->guidProduct.Data1!=0x0ce6054c) return DIENUM_CONTINUE;
    HRESULT hr=IDirectInput8_CreateDevice(joy->api,&d->guidInstance,&joy->dev,NULL);
    printf("DirectInput %s %08lx open=%08lx\n",d->tszProductName,d->guidProduct.Data1,hr);
    return SUCCEEDED(hr)?DIENUM_STOP:DIENUM_CONTINUE;
}

static int poll_pad(struct joystick *joy) {
    DIPROPDWORD id={{sizeof(id),sizeof(DIPROPHEADER),0,DIPH_DEVICE},0};
    HRESULT hr=IDirectInput8_EnumDevices(joy->api,DI8DEVCLASS_GAMECTRL,find_pad,joy,DIEDFL_ATTACHEDONLY);
    if(FAILED(hr) || !joy->dev) {printf("DirectInput enumeration %08lx, no pad\n",hr);return 0;}
    hr=IDirectInputDevice8_SetDataFormat(joy->dev,&c_dfDIJoystick2);
    if(SUCCEEDED(hr))hr=IDirectInputDevice8_SetCooperativeLevel(joy->dev,GetDesktopWindow(),DISCL_NONEXCLUSIVE|DISCL_BACKGROUND);
    if(SUCCEEDED(hr))hr=IDirectInputDevice8_Acquire(joy->dev);
    printf("DirectInput acquire=%08lx\n",hr);
    if(FAILED(hr))return 0;
    int reads=0;
    for(int i=0;i<45;i++){
        DIJOYSTATE2 state={0};
        IDirectInputDevice8_Poll(joy->dev);
        if(SUCCEEDED(IDirectInputDevice8_GetDeviceState(joy->dev,sizeof(state),&state)))reads++;
        Sleep(12);
    }
    hr=IDirectInputDevice8_GetProperty(joy->dev,DIPROP_VIDPID,&id.diph);
    printf("DirectInput reads=%d VIDPID=%08lx hr=%08lx\n",reads,id.dwData,hr);
    joy->vidpid=SUCCEEDED(hr)?id.dwData:0;
    return reads>1;
}

static const PROPERTYKEY container = {{0x8c7ed206,0x3f8a,0x4827,{0xb3,0xab,0xae,0x9e,0x1f,0xae,0xfc,0x6c}},2};

/* Poll the controller while feeding WASAPI. Keep both operations on the
 * calling thread and release the trigger even on an audio error. */
struct samples {
    int handle;
    int (*read)(int,void*);
    int (*feedback)(int,int*);
    unsigned char previous[512];
    int updates, armed, pushing, peak, motion, repeat;
};
static void sample_pad(struct samples *s) {
    if(!s) return;
    unsigned char state[512]={0};
    int status[8]={0};
    if(!s->read(s->handle,state)){
        if(memcmp(state,s->previous,100)!=0) s->updates++;
        memcpy(s->previous,state,sizeof state);
        if(state[9]>s->peak) s->peak=state[9];
        if(abs(state[4]-128)>40 || abs(state[5]-128)>40) s->motion++;
    }
    if(!s->feedback(s->handle,status)){
        s->armed+=status[1]==1;
        s->pushing+=status[1]==2;
    }
}

/* WASAPI shared mode, rear channels only. Never fall back to the desktop default. */
static HRESULT play(IAudioClient *c, WAVEFORMATEX *fmt, struct samples *samples) {
    IAudioRenderClient *render=NULL;
    UINT32 count, queued;
    DWORD frames=0, start=GetTickCount();
    HRESULT hr;
    if(fmt->nChannels!=4 || fmt->nSamplesPerSec!=48000 ||
       fmt->wBitsPerSample!=32 || fmt->wFormatTag!=WAVE_FORMAT_EXTENSIBLE ||
       ((WAVEFORMATEXTENSIBLE*)fmt)->SubFormat.Data1!=WAVE_FORMAT_IEEE_FLOAT ||
       ((WAVEFORMATEXTENSIBLE*)fmt)->dwChannelMask!=0x33) return E_INVALIDARG;
    hr=IAudioClient_Initialize(c,AUDCLNT_SHAREMODE_SHARED,0,1000000,0,fmt,NULL);
    if(FAILED(hr))return hr;
    hr=IAudioClient_GetBufferSize(c,&count);
    if(FAILED(hr))return hr;
    hr=IAudioClient_GetService(c,&IID_IAudioRenderClient,(void**)&render);
    if(FAILED(hr))return hr;
    hr=IAudioClient_Start(c);
    const DWORD length=samples && samples->repeat ? 300000 : 120000;
    while(SUCCEEDED(hr) && frames<length){
        if(GetTickCount()-start>length/48+3500){hr=E_FAIL;break;}
        Sleep(4);
        sample_pad(samples);
        hr=IAudioClient_GetCurrentPadding(c,&queued);
        if(FAILED(hr) || queued>=count)continue;
        UINT32 n=count-queued;
        BYTE *buf=NULL;
        hr=IAudioRenderClient_GetBuffer(render,n,&buf);
        if(FAILED(hr))break;
        float *p=(float*)buf;
        for(UINT32 j=0;j<n;j++,frames++){
            float v=.55f*sinf(6.283185307f*85.f*frames/48000.f);
            *p++=0; *p++=0;
            DWORD offset=frames%180000;
            *p++=(offset>=12000 && offset<48000)?v:0;
            *p++=(offset>=72000 && offset<108000)?v:0;
        }
        hr=IAudioRenderClient_ReleaseBuffer(render,n,0);
    }
    Sleep(150);
    IAudioClient_Stop(c);
    IAudioRenderClient_Release(render);
    return hr;
}

static int audio(const WCHAR *wanted, int output, struct samples *samples) {
    int ok=0;
    IMMDeviceEnumerator *e=NULL;
    IMMDeviceCollection *list=NULL;
    UINT n=0;
    HRESULT hr=CoCreateInstance(&CLSID_MMDeviceEnumerator,NULL,CLSCTX_ALL,&IID_IMMDeviceEnumerator,(void**)&e);
    if(FAILED(hr)) {printf("MMDevice error %lx\n",hr);return 0;}
    IMMDeviceEnumerator_EnumAudioEndpoints(e,eRender,DEVICE_STATE_ACTIVE,&list);
    if(list) IMMDeviceCollection_GetCount(list,&n);
    printf("Windows playback devices: %u\n",n);
    for(UINT i=0;i<n;i++) {
        IMMDevice *d=NULL;
        IPropertyStore *p=NULL;
        IAudioClient *c=NULL;
        WAVEFORMATEX *fmt=NULL;
        PROPVARIANT name={0},id={0};
        WCHAR guid[50]=L"unknown";
        if(FAILED(IMMDeviceCollection_Item(list,i,&d))) continue;
        if(SUCCEEDED(IMMDevice_OpenPropertyStore(d,STGM_READ,&p))) {
            IPropertyStore_GetValue(p,&PKEY_Device_FriendlyName,&name);
            IPropertyStore_GetValue(p,&container,&id);
            if(id.vt==VT_CLSID) StringFromGUID2(id.puuid,guid,50);
            IPropertyStore_Release(p);
        }
        if(SUCCEEDED(IMMDevice_Activate(d,&IID_IAudioClient,CLSCTX_ALL,NULL,(void**)&c)))
            IAudioClient_GetMixFormat(c,&fmt);
        printf("  %ls | container %ls | %u channels at %lu Hz\n",name.vt==VT_LPWSTR?name.pwszVal:L"?",guid,fmt?fmt->nChannels:0,fmt?fmt->nSamplesPerSec:0);
        if(fmt)printf("  format %x bits %d mask %lx\n",fmt->wFormatTag,fmt->wBitsPerSample,fmt->wFormatTag==0xfffe?((WAVEFORMATEXTENSIBLE*)fmt)->dwChannelMask:0);
        if(wanted && fmt && fmt->nChannels==4 && fmt->nSamplesPerSec==48000 && id.vt==VT_CLSID && !IsEqualGUID(id.puuid,&GUID_NULL) && !_wcsicmp(guid,wanted)){
            puts("Matched the controller to its four-channel audio endpoint.");
            if(output){
            puts("Sending left, then right waveform via WASAPI");
            hr=play(c,fmt,samples);
            printf("WASAPI result %08lx\n",hr);
            ok=SUCCEEDED(hr);
            }else ok=1;
        }
        CoTaskMemFree(fmt);
        if(c) IAudioClient_Release(c);
        PropVariantClear(&name); PropVariantClear(&id);
        IMMDevice_Release(d);
    }
    if(list) IMMDeviceCollection_Release(list);
    IMMDeviceEnumerator_Release(e);
    return ok;
}

#define API(name,...) int (*name)(__VA_ARGS__)=(void*)GetProcAddress(lib,#name); if(!name){puts("Missing " #name);return 2;}
int main(int argc,char **argv){
    setbuf(stdout,NULL);
    CoInitializeEx(NULL,COINIT_MULTITHREADED);

    if(argc<2) return 2;
    if(argc>2 && !strncmp(argv[2],"pnp",3))return pnp_inventory();
    char path[2048];
    snprintf(path,sizeof path,"Z:%s",argv[1]);
    for(char *s=path; *s; s++) if(*s=='/') *s='\\';
    if(argc>2 && (!strcmp(argv[2],"identity") || !strcmp(argv[2],"identity-buttons")))
        return identity(path,!strcmp(argv[2],"identity-buttons"));
    struct joystick joy={0};
    int with_effects=argc>2 && !strcmp(argv[2],"coexist-effects");
    int init3=argc>2 && !strcmp(argv[2],"init3");
    int coexist=init3 || with_effects || (argc>2 && !strcmp(argv[2],"coexist"));
    int start=slots("before Sony"),polled=0;
    if(coexist){
        HRESULT hr=DirectInput8Create(GetModuleHandle(NULL),DIRECTINPUT_VERSION,&IID_IDirectInput8A,(void**)&joy.api,NULL);
        if(FAILED(hr) || !poll_pad(&joy))return 10;
        polled=slots("with DirectInput only");
    }
    HMODULE lib=LoadLibraryA(path);
    if(!lib){printf("Pad DLL load failed %lu\n",GetLastError());return 2;}
    API(scePadInit,void)
    API(scePadIsControllerUpdateRequired,int)
    API(scePadOpen,int,int,int,void*)
    API(scePadGetControllerBusType,int,int*)
    API(scePadGetControllerType,int,int*)
    API(scePadGetContainerIdInformation,int,void*)
    API(scePadReadState,int,void*)
    API(scePadClose,int)
    API(scePadTerminate,void)
    API(scePadInit3,void*)
    API(scePadGetControllerInformation,int,void*)
    struct {void *(*alloc)(size_t); void (*release)(void*); unsigned flag; BYTE reserved[20];} param={malloc,free,1,{0}};
    int rc=init3?scePadInit3(&param):scePadInit();
    printf("scePadInit%s %08x\n",init3?"3":"",rc);
    if(rc<0) return 3;
    int h=scePadOpen(1,0,0,NULL);
    printf("scePadOpen %08x\n",h);
    if(h<0) return 4;
    BYTE info[512]={0};
    int status=scePadGetControllerInformation(h,info);
    printf("Controller info at open %08x connected=%u\n",status,info[12]);
    if(init3){
        ULONGLONG began=GetTickCount64();
        int retries=0;
        for(;;){
            Sleep(16);
            status=scePadGetControllerInformation(h,info);
            if(!status && info[12] && !scePadIsControllerUpdateRequired(h))break;
            if(GetTickCount64()-began>3000)break;
            scePadClose(h);
            h=scePadOpen(1,0,0,NULL);
            if(h<0)return 4;
            retries++;
        }
        printf("16 ms checks: %d reopens, connected=%u after %llu ms\n",retries,info[12],GetTickCount64()-began);
        if(!info[12])puts("Stopping retries to allow discovery");
    }
    int bus=0,type=0,changed=0;
    unsigned char state[512]={0},last[512]={0};
    for(int i=0;i<50;i++){
        Sleep(40);
        rc=scePadReadState(h,state);
        if(memcmp(last,state,100)) changed++;
        memcpy(last,state,sizeof state);
    }
    printf("scePadReadState %08x, changes %d, sticks %u %u %u %u\n",rc,changed,state[4],state[5],state[6],state[7]);
    status=scePadGetControllerInformation(h,info);
    int fw=scePadIsControllerUpdateRequired(h);
    printf("Controller info after polling %08x connected=%u firmware status=%08x\n",status,info[12],fw);
    int b=scePadGetControllerBusType(h,&bus),t=scePadGetControllerType(h,&type);
    printf("Bus %d (%08x), type %d (%08x) [USB=1 DualSense=2]\n",bus,b,type,t);
    struct {unsigned size; char data[8192];} id={8192,{0}};
    int r=scePadGetContainerIdInformation(h,&id);
    printf("Pad container %08x %.100ls\n",r,(WCHAR*)id.data);
    int native=slots("during Sony");
    if(init3){
        printf("Steam mapping during native ownership (diagnostic only): %d\n",identity(path,0));
        status=scePadGetControllerInformation(h,info);
        printf("Sony after Steam mapping: %08x connected=%u\n",status,info[12]);
    }
    int result=(changed && bus==1 && type==2 && !rc && !b && !t && !r)?0:5;
    if(init3 && (status || !info[12] || fw))result=12;
    if(!result && !audio((WCHAR*)id.data,0,NULL)){
        puts("No matching 48 kHz quad playback endpoint.");
        result=8;
    }
    int auto_test=argc>2 && !strcmp(argv[2],"automatic");
    if(!result && argc>2 && (auto_test || strcmp(argv[2],"effects")==0)){
        API(scePadSetTriggerEffect,int,void*)
        API(scePadSetVibrationMode,int,int)
        API(scePadGetTriggerEffectState,int,int*)
        if(!auto_test)puts("Waiting up to 180 seconds for Cross");
        DWORD start=GetTickCount();
        while(!auto_test && GetTickCount()-start<180000){
            if(scePadReadState(h,state)==0 && (state[1]&0x40))break;
            Sleep(10);
        }
        if(!auto_test && !(state[1]&0x40)){
            puts("No Cross press received"); result=6;
        }else{
            puts(auto_test?"Testing R2 for two seconds":"Cross received. Testing R2 for six seconds");
            unsigned char trigger[120]={0};
            trigger[0]=2; trigger[64]=1; trigger[72]=2; trigger[73]=5;
            int on=scePadSetTriggerEffect(h,trigger);
            int peak=0,feedback=0,stick=0,armed=0;
            for(int i=0;i<(auto_test?200:600);i++){
                int status[8]={0};
                if(!scePadReadState(h,state)){
                    if(state[9]>peak)peak=state[9];
                    if(abs(state[4]-128)>40 || abs(state[5]-128)>40)stick=1;
                }
                if(!scePadGetTriggerEffectState(h,status)){
                    if(status[1]==2)feedback++;
                    if(status[1]==1)armed++;
                }
                Sleep(10);
            }
            memset(trigger+1,0,119);
            int off=scePadSetTriggerEffect(h,trigger);
            printf("Trigger set=%08x reset=%08x R2 peak=%d armed=%d feedback samples=%d stick moved=%d\n",on,off,peak,armed,feedback,stick);
            int mode=scePadSetVibrationMode(h,1);
            printf("Waveform mode=%08x\n",mode);
            Sleep(400);
            if(on||off||mode||!(armed+feedback)||(!auto_test && !peak))result=7;
            if(r || !audio((WCHAR*)id.data,1,NULL))result=8;
        }
    }
    if(!result && argc>2 && (with_effects || !strcmp(argv[2],"combined") || !strcmp(argv[2],"hands-on"))){
        API(scePadSetTriggerEffect,int,void*)
        API(scePadSetVibrationMode,int,int)
        API(scePadGetTriggerEffectState,int,int*)
        API(scePadSetVibration,int,void*)
        int interactive=!strcmp(argv[2],"hands-on");
        if(interactive){
            puts("Tap Cross, then gently squeeze R2 and move the left stick during the two left/right pairs (six seconds).");
            DWORD start=GetTickCount();
            int pressed=0;
            while(GetTickCount()-start<120000){
                if(!scePadReadState(h,state) && (state[1]&0x40)){pressed=1;break;}
                Sleep(10);
            }
            if(!pressed){ puts("Cross timed out"); result=6; }
        }
        if(!result){
            unsigned char motors[8]={100,100};
            int rumble=scePadSetVibrationMode(h,2);
            int begin=scePadSetVibration(h,motors);
            Sleep(450);
            motors[0]=motors[1]=0;
            int stop=scePadSetVibration(h,motors);
            Sleep(350);
            int wave=scePadSetVibrationMode(h,1);
            printf("Rumble mode=%08x start=%08x stop=%08x waveform mode=%08x\n",rumble,begin,stop,wave);
            struct samples s={.handle=h,.read=scePadReadState,.feedback=scePadGetTriggerEffectState,.repeat=interactive};
            unsigned char trigger[120]={0};
            trigger[0]=2; trigger[64]=1; trigger[72]=2; trigger[73]=5;
            int on=scePadSetTriggerEffect(h,trigger);
            Sleep(120);
            int played=audio((WCHAR*)id.data,1,&s);
            memset(trigger+1,0,119);
            int off=scePadSetTriggerEffect(h,trigger);
            printf("Simultaneous: set=%08x reset=%08x changes=%d armed=%d pushing=%d R2 peak=%d stick=%d\n",
                on,off,s.updates,s.armed,s.pushing,s.peak,s.motion);
            if(rumble||begin||stop||wave||on||off||s.updates<2||s.armed+s.pushing<2)result=7;
            if(!played)result=8;
            if(interactive && (!s.pushing||!s.motion||!s.peak))result=9;
        }
    }
    scePadClose(h);
    scePadTerminate();
    Sleep(350);
    int after=slots("after Sony");
    if(coexist){
        IDirectInputDevice8_Unacquire(joy.dev);
        IDirectInputDevice8_Release(joy.dev);
        IDirectInput8_Release(joy.api);
        Sleep(250);
        int released=slots("after DirectInput release");
        int expected=init3 && getenv("PROTON_SONY_AUTO_XINPUT") && !strcmp(getenv("PROTON_SONY_AUTO_XINPUT"),"0") ? 0 : 1;
        if(init3 && !expected && joy.vidpid!=0x0ce6054c)result=18;
        if(!result && (start!=expected || polled!=expected || native!=0 || after!=expected || released!=expected))result=11;
    }
    return result;
}
