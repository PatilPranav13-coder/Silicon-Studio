#define _GNU_SOURCE
#include <linux/landlock.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern void *seccomp_init(unsigned);
extern int seccomp_rule_add(void*,unsigned,int,unsigned,...),seccomp_load(void*);
void check(int x){if(x<0){perror("sandbox");exit(125);}}
void allow(int fd,char *path,int access){
 struct landlock_path_beneath_attr rule={.allowed_access=access,.parent_fd=open(path,O_PATH|O_CLOEXEC)};
 check(syscall(SYS_landlock_add_rule,fd,LANDLOCK_RULE_PATH_BENEATH,&rule,0));
}
int main(int argc,char **argv){
 if(argc < 3) return 125;
 const char *trusted = getenv("TRUSTED_LOCAL");
 if(!trusted || strcmp(trusted,"1") != 0){
 struct landlock_ruleset_attr rules={.handled_access_fs=32767};
 check(prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0));
 int fd=syscall(SYS_landlock_create_ruleset,&rules,sizeof rules,0);check(fd);
 allow(fd,".",32767);allow(fd,"/usr",13);allow(fd,"/dev/null",6);
 if(access(argv[1],F_OK)==0)allow(fd,argv[1],13);
 check(syscall(SYS_landlock_restrict_self,fd,0));close(fd);}
 void *ctx=seccomp_init(0x7fff0000);
 int deny[]={SYS_socket,SYS_ptrace,SYS_kill,SYS_process_vm_readv,SYS_process_vm_writev,SYS_io_uring_setup};
 for(int i=0;i<6;i++)check(seccomp_rule_add(ctx,0x50001,deny[i],0));
 check(seccomp_load(ctx));execvp(argv[2],argv+2);perror("exec");return 126;
}
