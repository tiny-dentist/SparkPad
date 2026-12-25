#include <wbemidl.h>
/* Query the same Windows PnP inventory used to distinguish XInput devices. */
static int pnp_inventory(void){
    IWbemLocator *locator=NULL;
    IWbemServices *services=NULL;
    IEnumWbemClassObject *items=NULL;
    BSTR ns=SysAllocString(L"ROOT\\CIMV2"), cls=SysAllocString(L"Win32_PnPEntity");
    HRESULT hr=CoCreateInstance(&CLSID_WbemLocator,NULL,CLSCTX_INPROC_SERVER,&IID_IWbemLocator,(void**)&locator);
    if(SUCCEEDED(hr))hr=IWbemLocator_ConnectServer(locator,ns,NULL,NULL,NULL,0,NULL,NULL,&services);
    if(SUCCEEDED(hr))hr=IWbemServices_CreateInstanceEnum(services,cls,WBEM_FLAG_FORWARD_ONLY|WBEM_FLAG_RETURN_IMMEDIATELY,NULL,&items);
    int total=0,ig=0,usb=0;
    while(SUCCEEDED(hr)){
        IWbemClassObject *obj=NULL;
        ULONG n=0;
        hr=IEnumWbemClassObject_Next(items,10000,1,&obj,&n);
        if(!n)break;
        VARIANT id;
        VariantInit(&id);
        if(SUCCEEDED(IWbemClassObject_Get(obj,L"DeviceID",0,&id,NULL,NULL)) && V_VT(&id)==VT_BSTR){
            const WCHAR *s=V_BSTR(&id);
            if(wcsstr(s,L"VID_054C&PID_0CE6")){
                total++;
                ig+=wcsstr(s,L"IG_")!=NULL;
                usb+=wcsstr(s,L"HID\\VID_054C&PID_0CE6&MI_03")!=NULL;
            }
        }
        VariantClear(&id);
        IWbemClassObject_Release(obj);
    }
    printf("WMI result=%08lx DualSense IDs=%d IG_ matches=%d USB HID=%d\n",hr,total,ig,usb);
    if(items)IEnumWbemClassObject_Release(items);
    if(services)IWbemServices_Release(services);
    if(locator)IWbemLocator_Release(locator);
    SysFreeString(ns);SysFreeString(cls);
    return hr!=WBEM_S_FALSE || !usb ? 20 : ig ? 21 : 0;
}
