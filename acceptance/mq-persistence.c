/* Dedicated idle lab client only. Explicit syncpoint, persistent MQPUT,
 * exact MsgId MQGET, and rollback on payload mismatch. No business queue use. */
#include <cmqc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

static int object_name(const char *s, int maxlen, int queue) {
    size_t i,n=strlen(s);
    if (!n || n>(size_t)maxlen || s[0]<'A' || s[0]>'Z') return 0;
    if (queue && (n<5 || strncmp(s,"LAB.",4))) return 0;
    for (i=0;i<n;i++)
        if (!((s[i]>='A'&&s[i]<='Z')||(s[i]>='0'&&s[i]<='9')||s[i]=='_'||(queue&&s[i]=='.')))
            return 0;
    return 1;
}
static int hexval(char ch) {
    if (ch>='0'&&ch<='9') return ch-'0';
    if (ch>='a'&&ch<='f') return ch-'a'+10;
    if (ch>='A'&&ch<='F') return ch-'A'+10;
    return -1;
}
static int hexstr(const char *s,size_t n) {
    size_t i;
    if(strlen(s)!=n)return 0;
    for(i=0;i<n;i++)if(hexval(s[i])<0)return 0;
    return 1;
}
static int env_nonempty(const char *s) {
    const char *v=getenv(s); return v&&*v;
}
static int ok(const char *stage,MQLONG cc,MQLONG rc) {
    if(cc==MQCC_OK&&rc==MQRC_NONE)return 1;
    fprintf(stderr,"%s: CC=%ld MQRC=%ld\n",stage,(long)cc,(long)rc);
    return 0;
}
static void print_id(const MQMD *md) {
    size_t i;
    printf("MESSAGE_ID=");
    for(i=0;i<MQ_MSG_ID_LENGTH;i++)printf("%02x",(unsigned char)md->MsgId[i]);
    printf("\n"); fflush(stdout);
}
int main(int argc,char **argv) {
    MQHCONN h=MQHC_UNUSABLE_HCONN;
    MQHOBJ o=MQHO_UNUSABLE_HOBJ;
    MQCNO cno={MQCNO_DEFAULT};
    MQOD od={MQOD_DEFAULT};
    MQMD md={MQMD_DEFAULT};
    MQPMO pmo={MQPMO_DEFAULT};
    MQGMO gmo={MQGMO_DEFAULT};
    MQLONG cc,rc,len=0;
    char payload[80],received[256];
    const char *url=getenv("MQCCDTURL"),*key=getenv("MQSSLKEYR");
    int put,success=0,uow=0;
    size_t i;
    if(argc!=6&&argc!=7)goto usage;
    put=!strcmp(argv[1],"put");
    if((put&&argc!=6)||(!put&&(argc!=7||strcmp(argv[1],"get"))))goto usage;
    if(strcmp(argv[argc-1],"--isolated-lab")||!object_name(argv[2],48,0)||
       !object_name(argv[3],48,1)||!hexstr(argv[4],32)||
       (!put&&!hexstr(argv[5],MQ_MSG_ID_LENGTH*2)))goto usage;
    if(!url||strncmp(url,"file:///",8)||!key||key[0]!='/'||
       !env_nonempty("MQCERTLABL")||env_nonempty("MQSERVER")||
       env_nonempty("MQCHLLIB")||env_nonempty("MQCHLTAB")||env_nonempty("MQSNOAUT")) {
        fprintf(stderr,"STOP: use explicit local CCDT, TLS key repository and certificate label; no alternate MQ routing\n");
        return 2;
    }
    snprintf(payload,sizeof(payload),"MQ_NATIVEHA_ACCEPTANCE:%s",argv[4]);
    cno.Options=MQCNO_CLIENT_BINDING;
    MQCONNX(argv[2],&cno,&h,&cc,&rc);
    if(!ok("MQCONNX",cc,rc))goto cleanup;
    memset(od.ObjectName,' ',sizeof(od.ObjectName));
    memcpy(od.ObjectName,argv[3],strlen(argv[3]));
    MQOPEN(h,&od,MQOO_FAIL_IF_QUIESCING|MQOO_INQUIRE|
           (put?MQOO_OUTPUT:MQOO_INPUT_EXCLUSIVE),&o,&cc,&rc);
    if(!ok("MQOPEN",cc,rc))goto cleanup;
    if(put) {
        MQLONG selectors[2]={MQIA_CURRENT_Q_DEPTH,MQIA_DEF_PERSISTENCE};
        MQLONG values[2]={0,0};
        MQINQ(h,o,2,selectors,2,values,0,NULL,&cc,&rc);
        if(!ok("MQINQ",cc,rc))goto cleanup;
        if(values[0]!=0||values[1]!=MQPER_PERSISTENT) {
            fprintf(stderr,"STOP: test queue must be dedicated, empty and persistent by default\n");
            goto cleanup;
        }
        md.Persistence=MQPER_PERSISTENT;
        memcpy(md.Format,MQFMT_STRING,MQ_FORMAT_LENGTH);
        pmo.Options=MQPMO_SYNCPOINT|MQPMO_NEW_MSG_ID|MQPMO_FAIL_IF_QUIESCING;
        uow=1;
        MQPUT(h,o,&md,&pmo,(MQLONG)strlen(payload),payload,&cc,&rc);
        if(!ok("MQPUT",cc,rc))goto cleanup;
        print_id(&md); /* Preserve ID even if the following commit outcome is uncertain. */
    } else {
        for(i=0;i<MQ_MSG_ID_LENGTH;i++)
            md.MsgId[i]=(MQBYTE)((hexval(argv[5][i*2])<<4)|hexval(argv[5][i*2+1]));
        gmo.Version=MQGMO_VERSION_2;
        gmo.MatchOptions=MQMO_MATCH_MSG_ID;
        gmo.Options=MQGMO_SYNCPOINT|MQGMO_WAIT|MQGMO_FAIL_IF_QUIESCING;
        gmo.WaitInterval=5000;
        uow=1;
        MQGET(h,o,&md,&gmo,sizeof(received),received,&len,&cc,&rc);
        if(!ok("MQGET exact ID",cc,rc))goto cleanup;
        if(len!=(MQLONG)strlen(payload)||memcmp(received,payload,(size_t)len)||
           md.Persistence!=MQPER_PERSISTENT) {
            fprintf(stderr,"STOP: payload or persistence mismatch; rolling back retrieval\n");
            goto cleanup;
        }
    }
    MQCMIT(h,&cc,&rc);
    if(!ok("MQCMIT",cc,rc)) {
        fprintf(stderr,"STOP: ambiguous commit outcome; inspect exact message ID; never retry PUT blindly\n");
        goto cleanup;
    }
    uow=0;
    success=1;
    printf("%s_COMMIT_OK\n",put?"PUT":"GET_EXACT_PERSISTENT_PAYLOAD");
cleanup:
    if(uow&&h!=MQHC_UNUSABLE_HCONN) {
        MQBACK(h,&cc,&rc);if(!ok("MQBACK",cc,rc))success=0;
    }
    if(o!=MQHO_UNUSABLE_HOBJ) {
        MQCLOSE(h,&o,MQCO_NONE,&cc,&rc);if(!ok("MQCLOSE",cc,rc))success=0;
    }
    if(h!=MQHC_UNUSABLE_HCONN) {
        MQDISC(&h,&cc,&rc);if(!ok("MQDISC",cc,rc))success=0;
    }
    return success?0:1;
usage:
    fprintf(stderr,"Usage: mq-persistence put QM LAB.QUEUE TOKEN32 --isolated-lab\n"
                   "       mq-persistence get QM LAB.QUEUE TOKEN32 MSGID48 --isolated-lab\n");
    return 2;
}
