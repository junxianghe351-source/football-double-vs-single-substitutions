# Primary estimator and whole-match interval. Run only on locally regenerated inputs.
suppressPackageStartupMessages({library(data.table);library(splines)})
options(digits=17,stringsAsFactors=FALSE)
setDTthreads(1L)
add_source=TRUE
args=commandArgs(TRUE)
stopifnot(length(args)==1L)
folder=normalizePath(args[1])
cats=list(score3=c("draw","behind","ahead"),remP_f=c("5","4","3"),remP_o=c("5","4","3"),remW_o=c("3","2"),
 ht_f=c("0","1","2"),ht_o=c("0","1","2"),last_owner=c("focal","other","UNKNOWN"),last_zone=c("middle","back","front","UNKNOWN"),
 dead_hint=c("other","foul","out","goal","UNKNOWN"),knockout=c("0","1","UNKNOWN"))
numericX=strsplit("gd home_list policy bench_f bench_o bench_proxy_f bench_proxy_o since_f since_o none_f none_o yc_f yc_o inj_f inj_o rF_f rF_o rPass_f rPass_o rShot_f rShot_o rShare earlyPass earlyShot earlyShare"," ")[[1]]
keyhist=c("rF_f","rF_o","rPass_f","rPass_o","rShot_f","rShot_o","earlyPass","earlyShot")
binaryX=c("home_list","policy","bench_proxy_f","bench_proxy_o","none_f","none_o","inj_f","inj_o")
header=c("row_uid","match_cluster_id","stratum","competition_id","season_id","source_group","window_order","A","B_cat","elig_flags","sec2",names(cats),numericX)
makeX=function(d,full=TRUE){
 n=nrow(d);s=d$stratum; cs=paste(d$competition_id,d$season_id,sep="/")
 z=list();varlist=list();ind=binaryX
 for(k in numericX){
    v=as.numeric(d[[k]]);u=is.na(v)
    if(any(u)){
       vv=v;glob=if(all(u))0 else median(v[!u])
       for(g in unique(cs[u])){
           sel=cs==g;t=v[sel & !u]
           vv[sel & u]=if(length(t))median(t) else glob
       }
       v=vv;ki=paste0("missing_",k);z[[ki]]=as.numeric(u);ind=c(ind,ki)
    }
    z[[k]]=v
 }
 for(k in names(cats)){
    a=as.character(d[[k]]);a[is.na(a)]="UNKNOWN";lv=cats[[k]]
    stopifnot(all(a %in% lv))
    for(v in lv){
        nm=paste(k,v,sep="_");b=as.numeric(a==v);ind=c(ind,nm)
        if(v==lv[1])varlist[[nm]]=b else z[[nm]]=b
    }
 }
 # Four prespecified products of unstandardized indicators, then scale once.
 if(add_source){
   for(gg in c("women_tournament","men_tournament")){
     for(vv in c("ht_o_0","last_zone_front")){
       nm=paste0("src_",gg,"__",vv)
       z[[nm]]=as.numeric(d$source_group==gg)*(if(vv=="ht_o_0")varlist$ht_o_0 else z$last_zone_front)
       ind=c(ind,nm)
     }
   }
 }
 varlist$sec2=d$sec2
 ns3=splines::ns(d$sec2,knots=c(540,1200),Boundary.knots=c(120,1800),intercept=FALSE)
 for(j in 1:3) z[[paste0("sec_ns",j)]]=as.numeric(ns3[,j])
 for(g in c("ahead","behind"))z[[paste0("time_x_",g)]]=(d$sec2-960)/600*as.numeric(d$score3==g)
 varlist$rF_net=z$rF_f-z$rF_o;varlist$rShot_net=z$rShot_f-z$rShot_o
 id=factor(s,levels=sort(unique(s)))
 it=diag(nlevels(id))[as.integer(id),,drop=FALSE];colnames(it)=paste0("layer_",levels(id))
 ind=c(ind,colnames(it))
 raw=do.call(cbind,z);center=colMeans(raw)
 Z=sweep(raw,2,center);sd0=sqrt(colMeans(Z^2));keep=sd0>0 & (apply(raw,2,max)!=apply(raw,2,min))
 M=cbind(it,sweep(Z[,keep,drop=FALSE],2,sd0[keep],"/"))
 stopifnot(all(is.finite(M)))
 list(M=M,pen=c(rep(0,ncol(it)),rep(1,sum(keep))),raw=if(full)cbind(raw,do.call(cbind,varlist),it) else NULL,
   binary=ind,removed=colnames(raw)[!keep],center=center,sd=sd0,levels=levels(id))
}
solve_logit=function(M,y,pen){
 q=function(b){t=as.vector(M%*%b);sum(pmax(t,0)+log1p(exp(-abs(t)))-y*t)+sum(b*b*pen)/2}
 grad=function(b)as.vector(crossprod(M,plogis(M%*%b)-y))+pen*b
 b=numeric(ncol(M));method="Newton";tol=1e-7
 for(it in 0:200){
    p=as.vector(plogis(M%*%b));g=as.vector(crossprod(M,p-y))+pen*b
    if(max(abs(g))<=tol || it==200)break
    H=crossprod(M*sqrt(p*(1-p)));diag(H)=diag(H)+pen
    step=tryCatch(as.vector(solve(H,g)),error=function(e)NA_real_)
    if(any(!is.finite(step)))break
    scale=1;obj=q(b);slope=sum(g*step);accepted=FALSE
    for(j in 0:40){
        new=b-scale*step
        if(q(new)<=obj-1e-4*scale*slope){b=new;accepted=TRUE;break}
        scale=scale/2
    }
    if(!accepted)break
 }
 nb=b;ng=max(abs(grad(nb)));ne=as.vector(plogis(M%*%nb));ni=it
 bg=NA_real_;bexit=NA_integer_;attempt=FALSE;delta=NA_real_
 if(ng>tol){
    method="BFGS";tol=1e-6
    op=optim(numeric(ncol(M)),q,grad,method="BFGS",control=list(maxit=2000,reltol=1e-15))
    b=op$par;it=unname(op$counts[1]);bg=max(abs(grad(b)));bexit=op$convergence
    be=as.vector(plogis(M%*%b))
    # No modification to either previous success. One fully guarded step only.
    if(all(is.finite(c(nb,b,ng,bg,ne,be))) && ng>1e-7 && ng<=1e-3 && bg>1e-6 &&
       all(ne>0 & ne<1 & be>0 & be<1)){
       attempt=TRUE
       H=crossprod(M*sqrt(ne*(1-ne)));diag(H)=diag(H)+pen
       cand=tryCatch(nb-as.vector(solve(H,grad(nb))),error=function(e)NA_real_)
       if(all(is.finite(cand))){
         p=as.vector(plogis(M%*%cand));cg=grad(cand);gm=max(abs(cg));oldq=q(nb);delta=q(cand)-oldq
         if(all(is.finite(c(p,cg,oldq,delta))) && all(p>0 & p<1) && gm<=1e-7 && gm<.5*ng &&
            abs(delta)<=64*.Machine$double.eps*max(1,abs(oldq)) && max(abs(cg[pen==0]))<=1e-5){
             b=cand;method="LOCAL_NEWTON_OK";tol=1e-7;it=1L
         }
       }
    }
 }
 eta=as.vector(M%*%b);e=plogis(eta);gm=max(abs(grad(b)))
 reason=if(!all(is.finite(c(e,eta,gm,b)))) "NONFINITE" else if(any(e<=0|e>=1)) "BOUNDARY" else if(gm>tol) "GRADIENT" else "OK"
 list(e=e,eta=eta,beta=b,method=method,iterations=it,maxgrad=gm,ok=reason=="OK",reason=reason,
      ng=ng,ni=ni,bg=bg,bexit=bexit,attempt=attempt,delta=delta)
}



d=fread(file.path(folder,'primary.csv'),na.strings=c('','NA'),colClasses=list(character=c('row_uid','stratum','match_cluster_id')))
frame=fread(file.path(folder,'frame.csv'),colClasses=list(character='match_cluster_id'))
stopifnot(nrow(frame)==1089,nrow(d)==1570,sum(d$A)==701,length(unique(d$stratum))==23,all(is.finite(d$Y)),!anyNA(d[,..numericX]))
setorder(d,competition_id,season_id,window_order,A)
fg=split(seq_len(nrow(frame)),factor(paste(frame$competition_id,frame$season_id),levels=unique(paste(frame$competition_id,frame$season_id))))
midx=match(d$match_cluster_id,frame$match_cluster_id)
stopifnot(!anyNA(midx))

B=5000;RNGkind("L'Ecuyer-CMRG","Inversion","Rejection");set.seed(20261217)
mult=matrix(0L,nrow=nrow(frame),ncol=B)
for(i in seq_len(B))for(vg in fg){
    ng=length(vg);mult[vg,i]=tabulate(sample.int(ng,ng,replace=TRUE),nbins=ng)
}

estimate=function(z,original=NULL){
   support=z[,.(ok=any(A==1)&any(A==0)),by=stratum][ok==TRUE,stratum]
   if(!is.null(original)&&sum(original$pi[!original$stratum%in%support])>.10)return(NULL)
   z=copy(z[stratum%in%support]);if(!nrow(z))return(NULL)
   mm=makeX(z)
   fit=solve_logit(mm$M,z$A,mm$pen)
   if(!fit$ok)return(NULL)
   z[,w:=ifelse(A==1,1-fit$e,fit$e)]
   masses=z[,.(w0=sum(w[A==0]),w1=sum(w[A==1])),by=stratum]
   if(max(abs(masses$w1-masses$w0))>1e-5)return(NULL)
   masses[,pi:=(w0+w1)/sum(w0+w1)]
   z[masses,on='stratum',pi:=i.pi]
   z[,p:=pi*w/sum(w),by=.(stratum,A)]
   stopifnot(all(abs(z[,sum(p),by=A]$V1-1)<1e-10))
   list(delta=z[,sum((2*A-1)*p*Y)],weights=masses)
}
ref=estimate(d);stopifnot(!is.null(ref))
draws=vapply(seq_len(B),function(i){
    ind=rep.int(seq_len(nrow(d)),mult[midx,i])
    ans=estimate(d[ind],ref$weights)
    if(is.null(ans))NA_real_ else ans$delta
},numeric(1))
ok=is.finite(draws);stopifnot(sum(ok)>=4750)
ci=quantile(draws[ok],c(.025,.975),names=FALSE,type=7)
print(c(estimate=ref$delta,lower=ci[1],upper=ci[2],valid=sum(ok)))
