import { Module } from '@nestjs/common';
import { PrismaService } from './prisma.service';
import { JwtModule } from '@nestjs/jwt';
import { AuthController, JwtAuthGuard, RolesGuard } from './common/auth';
import { BeneficiariesController } from './modules/beneficiaries/beneficiaries.controller';
import { ProgramsController } from './modules/programs/programs.controller';
import { EnrollmentsController } from './modules/enrollments/enrollments.controller';
import { EligibilityController } from './modules/eligibility/eligibility.controller';
import { AnalyticsController } from './modules/analytics/analytics.controller';
import { ProjectsController } from './modules/projects/projects.controller';
@Module({ imports:[JwtModule.register({secret:process.env.JWT_SECRET||'local-development-secret-change-before-deploy',signOptions:{expiresIn:'8h'}})], controllers:[AuthController,BeneficiariesController, ProgramsController, ProjectsController, EnrollmentsController, EligibilityController, AnalyticsController], providers:[PrismaService,JwtAuthGuard,RolesGuard] })
export class AppModule {}
